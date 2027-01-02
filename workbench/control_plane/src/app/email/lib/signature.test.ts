/**
 * WS-17 SG-5b part 2 (`email_app_master_plan.md` §23.3.6): the server signs a
 * reply by its kind, so a composer must know each form of the signature. Else
 * a pop-out of a compact draft gets the full form under it, and the mail
 * carries two.
 *
 * Mutations caught: `openingBody` knows the form of new mail only, or signs a
 * kept body; `heldSignature` takes the first form and not the longest; the
 * read drops `signature_texts_held`, or a fresh read trusts the cache;
 * `moveSignature` signs no reply of `none`, or takes a name out of a
 * sentence; `openingBody` answers "signed" where the server does not, or the
 * reverse (`signatureCases.json`); the pane or the store does not
 * name a kept body.
 *
 * SG-5c, the composers ask by kind. Mutations caught: a seed takes the `new`
 * form for a reply; a From change takes the reply form; a slow read of an ended
 * turn writes; A, B, A in one wait ends on B; `placeOf` takes a form in the
 * middle of an old mail or in a `>` line, or drops the name that ends the new
 * text; a composer names no kind in a save, a send or "Draft with AI".
 *
 * SG-3d, a draft from before an edit. Mutations caught: an earlier form counts
 * in a quote, under a header in another language, beside words or above other
 * words; it loses to a form of now that is a part of it. The rows n1 and up
 * hold the shapes of a quote header. The rows p1 and up hold its signs.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ getAssistantSettings: vi.fn() }));
vi.mock("./api", () => api);

import {
  appendSignature, createSignatureTurns, dropSignatureForms, getSignatureForms, heldSignature,
  kindFrom, moveSignature, NO_FORMS, openingBody, refreshSignatureForms, seedReply, stripSignature, type SignatureForms,
} from "./signature";
import type { MailKind } from "./types";
import cases from "./signatureCases.json";

const FULL = "Asha Rao\nSales Lead\nContoso\n+91 98450 12345";
const SHORT = "Asha Rao · Sales Lead · Contoso · +91 98450 12345";
const forms = (reply: string): SignatureForms => ({ new: FULL, reply, forward: reply, held: [FULL, SHORT] });
/** A mailbox with no layout: one form in every mode. */
const one = (sig: string): SignatureForms =>
  ({ new: sig, reply: sig, forward: sig, held: sig ? [sig] : [] });
const MODES: [string, SignatureForms, string][] = [
  ["full", forms(FULL), FULL], ["short", forms(SHORT), SHORT], ["none", forms(""), ""],
];
const KINDS: MailKind[] = ["new", "reply", "forward"];
const signed = (form: string) => (form ? `Hi Ravi.\n\n${form}` : "Hi Ravi.");

describe("the read of the forms", () => {
  // The braces matter: vitest runs a returned function as a cleanup, and the mock
  // is a function. A fake that never answers would then hang the run.
  beforeEach(() => { api.getAssistantSettings.mockReset(); });

  it("takes the three texts from one cached call", async () => {
    api.getAssistantSettings.mockResolvedValue({
      signature: "", signature_text: FULL, signature_text_reply: FULL, signature_text_forward: "",
      signature_texts_held: [FULL, SHORT],
    });
    expect(await getSignatureForms("a-three"))
      .toEqual({ new: FULL, reply: FULL, forward: "", held: [FULL, SHORT] });
    expect((await getSignatureForms("a-three")).new).toBe(FULL);
    expect(api.getAssistantSettings).toHaveBeenCalledTimes(1);
  });

  it("reads the forms from before an edit, and an older gateway has none (SG-3d)", async () => {
    api.getAssistantSettings.mockResolvedValue({
      signature: "", signature_text: FULL, signature_texts_earlier: ["Asha Rao\nOld", ""],
    });
    expect((await getSignatureForms("a-earlier")).earlier).toEqual(["Asha Rao\nOld"]);
    api.getAssistantSettings.mockResolvedValue({ signature: "", signature_text: FULL });
    expect((await getSignatureForms("a-earlier", true)).earlier).toBeUndefined();
  });

  it("reads one text for each kind from an older gateway", async () => {
    api.getAssistantSettings.mockResolvedValue({ signature: "", signature_text: FULL });
    expect(await getSignatureForms("a-old")).toEqual(one(FULL));
  });

  it("knows the reply form of a gateway with no list", async () => {
    api.getAssistantSettings.mockResolvedValue({
      signature: "", signature_text: FULL, signature_text_reply: SHORT, signature_text_forward: SHORT,
    });
    expect((await getSignatureForms("a-mid")).held).toEqual([FULL, SHORT]);
  });

  it("reads again for a stored draft, and renews the cache", async () => {
    api.getAssistantSettings.mockResolvedValueOnce({ signature: "", signature_text: "Old" });
    await getSignatureForms("a-fresh");
    api.getAssistantSettings.mockResolvedValueOnce({ signature: "", signature_text: FULL });
    expect((await getSignatureForms("a-fresh", true)).new).toBe(FULL);
    expect((await getSignatureForms("a-fresh")).new).toBe(FULL);
    // A failed read keeps the forms that the session knows.
    api.getAssistantSettings.mockRejectedValueOnce(new Error("down"));
    expect((await getSignatureForms("a-fresh", true)).new).toBe(FULL);
  });

  it("gives no form on a failure, and reads again", async () => {
    api.getAssistantSettings.mockRejectedValueOnce(new Error("down"));
    expect(await getSignatureForms("a-down")).toEqual(NO_FORMS);
    api.getAssistantSettings.mockResolvedValue({ signature: "", signature_text: FULL });
    expect((await getSignatureForms("a-down")).new).toBe(FULL);
  });

  it("keeps no old signature after a save, when the refresh fails (SG-3b)", async () => {
    api.getAssistantSettings.mockResolvedValue({ signature_text: "Old" });
    expect((await getSignatureForms("a-saved")).new).toBe("Old");
    dropSignatureForms("a-saved");
    api.getAssistantSettings.mockRejectedValue(new Error("down"));
    expect(await getSignatureForms("a-saved")).toEqual(NO_FORMS);
    api.getAssistantSettings.mockResolvedValue({ signature_text: FULL });
    expect((await getSignatureForms("a-saved")).new).toBe(FULL);
  });

  describe("two saves close together (SG-3b, round 2)", () => {
    /** Two refreshes, with the answers in the hand of the test. */
    const two = (id: string) => {
      const asks: { ok: (s: unknown) => void; fail: (e: Error) => void }[] = [];
      api.getAssistantSettings.mockImplementation(() =>
        new Promise((ok, fail) => { asks.push({ ok, fail }); }));
      const page: string[] = [];
      const apply = (s: { signature_text?: string }) => { page.push(s.signature_text ?? ""); };
      const runs = [refreshSignatureForms(id, apply), refreshSignatureForms(id, apply)];
      return { asks, page, runs };
    };
    const cached = async (id: string) => {
      api.getAssistantSettings.mockReset().mockResolvedValue({ signature_text: "read again" });
      return (await getSignatureForms(id)).new;
    };

    it.each([["the first answer first", [0, 1]], ["the second answer first", [1, 0]]])("%s", async (_name, order) => {
      const id = `a-two-${order.join("")}`;
      const { asks, page, runs } = two(id);
      for (const i of order) { asks[i].ok({ signature_text: ["One", "Two"][i] }); await runs[i]; }
      expect(page).toEqual(["Two"]);
      expect(await cached(id)).toBe("Two");
    });

    it("keeps no text of save 1 when the read of save 2 fails", async () => {
      const { asks, page, runs } = two("a-two-fail");
      asks[1].fail(new Error("down")); await runs[1];
      asks[0].ok({ signature_text: "One" }); await runs[0];
      expect(page).toEqual([]);
      expect(await cached("a-two-fail")).toBe("read again");
    });

    it("takes no read of save 1 after the HTML of save 2 is in the store", async () => {
      const { asks, page, runs } = two("a-two-html");
      dropSignatureForms("a-two-html");
      asks[1].ok({ signature_text: "Two" }); await runs[1];
      asks[0].ok({ signature_text: "One" }); await runs[0];
      expect(page).toEqual([]);
      expect(await cached("a-two-html")).toBe("read again");
    });
  });

  it("does not cache a read that began before the save (SG-3b)", async () => {
    let answer: (s: unknown) => void = () => {};
    api.getAssistantSettings.mockReturnValue(new Promise((done) => { answer = done; }));
    const late = getSignatureForms("a-race");
    dropSignatureForms("a-race");
    answer({ signature_text: "Old" });
    await late;
    api.getAssistantSettings.mockResolvedValue({ signature_text: FULL });
    expect((await getSignatureForms("a-race")).new).toBe(FULL);
  });
});

describe("the form that a body holds", () => {
  it("finds the full and the compact form", () => {
    expect(heldSignature(signed(FULL), forms(SHORT))).toBe(FULL);
    expect(heldSignature(signed(SHORT), forms(SHORT))).toBe(SHORT);
    expect(heldSignature("Hi Ravi.", forms(""))).toBe("");
    // In the trailing quote, a pasted form counts and a layout form does not.
    expect(heldSignature(`Hi.\n\n> ${SHORT}`, one(SHORT))).toBe(SHORT);
    expect(heldSignature(`Hi.\n\n> ${SHORT}`, forms(SHORT))).toBe("");
  });

  it("takes the longest, because the compact text can start the full one", () => {
    const both = {
      new: "Asha Rao\nasha@example.com", reply: "Asha Rao", forward: "Asha Rao",
      held: ["Asha Rao", "Asha Rao\nasha@example.com"],
    };
    expect(heldSignature(`Hi.\n\n${both.new}`, both)).toBe(both.new);
    expect(stripSignature(`Hi.\n\n${both.new}`, both)).toBe("Hi.");
  });

  it.each(MODES)("counts a body with only its signature as no text, in %s", (_m, f, held) => {
    for (const form of [FULL, held]) expect(stripSignature(form, f).trim()).toBe("");
    expect(stripSignature(signed(held), f)).toBe("Hi Ravi.");
  });
});

describe("a compact form that is only a name", () => {
  const NAME = "Ravi Kumar";
  const CARD = `${NAME}\nravi@example.com`;
  const f: SignatureForms = { new: CARD, reply: NAME, forward: NAME, held: [CARD, NAME] };
  const home = one("-- Ravi, Home");
  const TEXT = `${NAME} will call you at five.\nAsk for ${NAME}`;
  const QUOTE = `On Mon, Lee wrote:\nHi\n${NAME}`;

  it("counts as signed at the end of a line, as on the server, and the words stay", () => {
    for (const box of [f, one(NAME)]) {
      expect(heldSignature(TEXT, box)).toBe(NAME);
      expect(openingBody(TEXT, box, "reply")).toBe(TEXT);
      // One form: the first match that counts. A layout: the match that ends
      // the new text (SG-5c). The name in the middle of a line stays.
      const [call] = TEXT.split("\n");
      expect(moveSignature(TEXT, box, home)).toBe(`${call}\nAsk for ${home.new}`);
      expect(stripSignature(TEXT, box)).toBe(`${call}\nAsk for`);
      // With words under it, only the one form still counts it.
      expect(moveSignature(`${TEXT}\n\nBye.`, f, home)).toBe(`${TEXT}\n\nBye.`);
    }
  });

  it("is not a signature when the sentence goes on after it (task 6608)", () => {
    const call = `${NAME} will call you at five.`;
    for (const box of [f, one(NAME)]) {
      expect(heldSignature(call, box)).toBe("");
      expect(openingBody(call, box, "reply")).toBe(`${call}\n\n${NAME}`);
      expect(openingBody(call, box, "new")).toBe(`${call}\n\n${box.new}`);
      expect(stripSignature(call, box)).toBe(call);
      // No old signature is there, so a change of From changes no word.
      expect(moveSignature(call, box, home)).toBe(call);
      // The composer opened with a signature, so that one goes, and only that.
      expect(moveSignature(openingBody(call, box, "reply"), box, home))
        .toBe(`${call}\n\n${home.new}`);
    }
    expect(appendSignature(call, NAME)).toBe(`${call}\n\n${NAME}`);
  });

  it("counts the last match on whole lines, so the words of the member stay", () => {
    const body = `${NAME}\nis the person to ask. ${NAME} knows.\n\n${NAME} `;
    expect(moveSignature(body, f, home))
      .toBe(`${NAME}\nis the person to ask. ${NAME} knows.\n\n${home.new} `);
    expect(stripSignature(body, f)).toBe(`${NAME}\nis the person to ask. ${NAME} knows.`);
  });

  it("counts the last match above the quote, and not the one in it", () => {
    expect(moveSignature(`Hi.\n\n${NAME}\n\n${QUOTE}`, f, home))
      .toBe(`Hi.\n\n${home.new}\n\n${QUOTE}`);
    expect(openingBody(`Hi.\n\n${QUOTE}`, f, "reply")).toBe(`Hi.\n\n${NAME}\n\n${QUOTE}`);
  });

  it("takes the last one on whole lines under a pasted mail, and none beside words there", () => {
    const pasted = "Yes.\n\nFrom: Lee\nSent: Monday\n\n";
    expect(moveSignature(`${pasted}${CARD}\n\nBye.\n\n${CARD}`, f, home))
      .toBe(`${pasted}${CARD}\n\nBye.\n\n${home.new}`);
    expect(moveSignature(`${pasted}Thanks, ${CARD}`, f, home)).toBe(`${pasted}Thanks, ${CARD}`);
  });

  it("finds a signature that starts with the line of a quote", () => {
    const ruled = one("_____\nRavi Kumar");
    expect(moveSignature(`Hi.\n\n${ruled.new}`, ruled, home)).toBe(`Hi.\n\n${home.new}`);
  });
});

/** Each row holds a text, what the composer opens with (`opens`), and what a
 *  change of From gives (`moves`). A missing key is the text unchanged. The
 *  `pasted` moves are literals from `swapSignature` of main (89e977b598), but
 *  for d1 and d2, where a name in a sentence stays (task 6608).
 *  `earlier` holds the forms from before an edit of the signature (SG-3d).
 *  `test_email_signature_resolver.py` proves `opens` with `_signed_draft`. */
describe.each(cases)("the table of the server: $id", (row) => {
  const earlier = (row as { earlier?: string[] }).earlier;
  const layout = (reply: string): SignatureForms =>
    ({ new: row.full, reply, forward: reply, held: [row.full, row.short], earlier });
  const boxes = {
    pasted: { ...one(row.pasted), earlier }, full: layout(row.full), short: layout(row.short), none: layout(""),
  };
  const opens = row.opens as Record<string, string | undefined>;
  const moves = row.moves as Record<string, string | undefined>;

  it.each(Object.entries(boxes))("%s", (name, box) => {
    for (const [kind, key] of [["reply", "kept"], ["forward", "kept"], ["new", "fresh"]] as const) {
      const want = opens[`${name} ${key}`] ?? row.text;
      expect(openingBody(row.text, box, kind)).toBe(want);
      // The text of the box gets nothing more when it opens again.
      expect(openingBody(want, box, kind)).toBe(want);
    }
    expect(moveSignature(row.text, box, one("-- Ravi, Home"))).toBe(moves[name] ?? row.text);
  });
});

describe("a change of From makes a reply new mail", () => {
  const home = one("-- Asha, Home");

  it.each(MODES)("gives the form of the new mailbox once, in %s", (_m, f, held) => {
    expect(moveSignature(signed(held), f, home)).toBe(`Hi Ravi.\n\n${home.new}`);
  });

  it("puts it above a quote that the body holds", () => {
    const quote = "On Mon, Ravi wrote:\n> Ok?";
    expect(moveSignature(`Hi Ravi.\n\n${quote}`, forms(""), home))
      .toBe(`Hi Ravi.\n\n${home.new}\n\n${quote}`);
  });

  it("leaves no old signature on its own lines outside a `>` quote", () => {
    const own = (text: string, form: string) => `\n${text}\n`.replace(/\r/g, "").includes(`\n${form}\n`);
    let seen = 0;
    for (const row of cases) {
      const held = [row.full, row.short];
      // A form in an earlier mail with words after it stays (SG-5c).
      if (row.id.startsWith("j")) continue;
      // A text with two copies keeps one, as before (d2 and f3).
      if (held.reduce((n, form) => n + row.text.split(form).length - 1, 0) !== 1) continue;
      const boxes = [one(row.pasted), { new: row.full, reply: row.short, forward: row.short, held }];
      for (const box of boxes) {
        if (!box.held.some((form) => own(row.text, form))) continue;
        seen += 1;
        const moved = moveSignature(row.text, box, home);
        expect(box.held.some((form) => own(moved, form)), row.id).toBe(false);
      }
    }
    expect(seen).toBeGreaterThan(15);
  });

  it("adds no second signature of the new mailbox", () => {
    // The text holds it, so the server counts the mail as signed.
    for (const from of [forms(""), { ...one(FULL), reply: "", forward: "" }]) {
      expect(moveSignature(`Hi Ravi.\n\n${home.new}`, from, home)).toBe(`Hi Ravi.\n\n${home.new}`);
      expect(moveSignature("Hi Ravi.", from, home)).toBe(`Hi Ravi.\n\n${home.new}`);
    }
  });

  it("puts a signature with a dollar sign in as it is", () => {
    const price = one("Asha, $$ and $& and $1");
    for (const f of [one(FULL), forms(FULL)]) {
      expect(moveSignature(signed(FULL), f, price)).toBe(`Hi Ravi.\n\n${price.new}`);
    }
  });

  it("changes nothing in an unsigned text of a mailbox with one form, as before", () => {
    for (const from of [one(FULL), one("")]) {
      expect(moveSignature("Hi Ravi.", from, home)).toBe("Hi Ravi.");
    }
    expect(moveSignature("Hi Ravi.", forms(""), one(""))).toBe("Hi Ravi.");
    // The member took the signature out of a reply that carries one.
    expect(moveSignature("Hi Ravi.", forms(SHORT), home)).toBe("Hi Ravi.");
  });

  it("takes the old signature out when the new mailbox has none", () => {
    expect(moveSignature(signed(FULL), one(FULL), one(""))).toBe("Hi Ravi.");
  });
});

describe("the text that the composer opens with", () => {
  it.each(MODES)("keeps a stored reply as it is, in %s", (_m, f, held) => {
    for (const kind of ["reply", "forward"] as const) {
      expect(openingBody(signed(held), f, kind)).toBe(signed(held));
    }
  });

  it.each(MODES)("gives a fresh reply with a form no second one, in %s", (_m, f) => {
    for (const kind of KINDS) expect(openingBody(signed(FULL), f, kind)).toBe(signed(FULL));
    for (const kind of KINDS) expect(openingBody(signed(SHORT), f, kind)).toBe(signed(SHORT));
  });

  it("knows a compact draft after the mode changed to full", () => {
    for (const kind of KINDS) {
      expect(openingBody(signed(SHORT), forms(FULL), kind)).toBe(signed(SHORT));
    }
  });

  it.each(MODES)("shows the form that the server adds to an unsigned stored reply, in %s",
    (_m, f, held) => {
      for (const kind of ["reply", "forward"] as const) {
        expect(openingBody("Hi Ravi.", f, kind)).toBe(signed(held));
      }
    });

  it("signs above an Outlook quote that ends in a quote mark, as the server does", () => {
    const quote = "From: Lee\nSent: Monday\n\n> Hi.";
    expect(openingBody(`Yes.\n\n${quote}`, forms(SHORT), "reply")).toBe(`Yes.\n\n${SHORT}\n\n${quote}`);
    // One form: at the end, as on main. The server puts it above the quote.
    expect(openingBody(`Yes.\n\n${quote}`, one(FULL), "reply")).toBe(`Yes.\n\n${quote}\n\n${FULL}`);
  });

  it.each(MODES)("seeds a fresh mail with the full form, in %s", (_m, f) => {
    expect(openingBody("", f, "new")).toBe(FULL);
  });

  it("opens as before the kinds for a mailbox with one form", () => {
    for (const sig of [FULL, ""]) {
      // No body holds the compact form: a mailbox with a layout has two forms.
      for (const body of ["", "\n\n", "Hi.", "Hi.  \n", signed(FULL), FULL]) {
        for (const kind of KINDS) {
          expect(openingBody(body, one(sig), kind)).toBe(appendSignature(body, sig));
        }
      }
    }
  });
});

describe("the wiring", () => {
  const read = (rel: string) => readFileSync(join(__dirname, "..", rel), "utf-8");
  const compose = read("components/ComposePanel.tsx");
  const detail = read("components/EmailDetail.tsx");

  it("opens the composer through openingBody only", () => {
    expect(compose).toContain("createSignatureTurns(openingBody, setBody)");
    expect(compose).toContain("signature.open(accountId, openedKind, from, Boolean(keptBody));");
    for (const src of [compose, detail, read("components/ConversationView.tsx")]) {
      expect(src).not.toContain("appendSignature(");
    }
  });

  it("names a kept body in the pop-out and in a send that comes back", () => {
    expect(detail).toContain("keptBody: draftIdRef.current !== null,");
    expect(read("lib/emailStore.ts")).toContain("keptBody: Boolean(p.replyToMessageId),");
    expect(read("page.tsx")).toContain("keptBody={composeDefaults?.keptBody}");
  });

  it("moves the signature on a change of From", () => {
    expect(compose).toContain("if (!(await signature.change(next))) return;");
    expect(detail).toContain("if (!email || !(await signature.change(next))) return;");
  });

  it("opens the inline reply with the form of its mode, and ends it on a close (SG-5c)", () => {
    expect(detail).toContain("createSignatureTurns(seedReply, setReplyBody)");
    expect(detail).toContain(
      'void signature.open(mailboxId ?? "", mode === "forward" ? "forward" : "reply");');
    expect(detail).toMatch(/if \(!replyMode\) signature\.end\(\);\s*\}, \[replyMode, signature\]\);/);
    expect(compose).toMatch(/if \(!open\) \{[\s\S]{0,250}signature\.end\(\);\s*return;/);
  });

  it("names the kind to the composer, from each door (SG-5c)", () => {
    const page = read("page.tsx");
    expect(page.match(/^ {12}kind: "reply",$/gm)).toHaveLength(2);
    expect(page.match(/^ {12}kind: "forward",$/gm)).toHaveLength(1);
    expect(page).toContain("kind={composeDefaults?.kind}");
    expect(detail).toMatch(/kind: replyMode === "forward" \? "forward" : "reply",\s*\/\/ The server holds/);
    expect(compose).toContain('const openedKind = kind ?? (replyToMessageId ? "reply" : "new");');
    expect(compose).toContain("const mailKind = kindFrom(openedKind, accountId, fromId);");
  });

  it("names a forward in each save and each send (SG-5c)", () => {
    expect(compose).toContain('const namedKind = mailKind === "forward" ? mailKind : undefined;');
    // Three saves, the direct send and the send with the undo window.
    expect(compose.match(/^ *kind: namedKind,$/gm)).toHaveLength(5);
    expect(detail).toContain('kind: isForward && sameConversation ? "forward" : undefined,');
  });

  it("names the kind to Draft with AI in each composer (SG-5c)", () => {
    expect(compose).toContain("kind: mailKind,");
    expect(detail).toContain(
      'kind: kindFrom(replyMode === "forward" ? "forward" : "reply", mailboxId ?? "", fromId),');
    const card = read("components/ConversationView.tsx");
    expect(card).toContain(
      'const draftKind = isForwardSubject(draft.subject) ? "forward" : hasReplyTarget ? "reply" : undefined;');
    expect(card.match(/^ *kind: draftKind,$/gm)).toHaveLength(2);
  });

  it("keeps the open draft off the stale list when the From comes back (SG-5c)", () => {
    expect(compose).toContain("if (live >= 0) staleDraftsRef.current.splice(live, 1);");
  });
});

/** One composer with no React: the text, and reads that the test ends. */
function composer(seed: typeof openingBody, boxes: Record<string, SignatureForms>, text = "") {
  const state = { text, reads: [] as string[] };
  const waits: Record<string, (() => void)[]> = {};
  const slow = new Set<string>();
  const turns = createSignatureTurns(
    seed,
    (update) => { state.text = update(state.text); },
    async (id) => {
      state.reads.push(String(id));
      if (slow.has(String(id))) {
        await new Promise<void>((done) => (waits[String(id)] ??= []).push(done));
      }
      return boxes[String(id)] ?? NO_FORMS;
    },
  );
  const release = async (id: string) => {
    slow.delete(id);
    for (const done of waits[id]?.splice(0) ?? []) done();
    await new Promise((done) => setImmediate(done));
  };
  return { state, turns, slow, release };
}

describe("the composers ask by kind (SG-5c)", () => {
  const A = forms(SHORT);
  const B: SignatureForms = { new: "Ravi, B\nContoso", reply: "Ravi, B", forward: "Ravi, B", held: ["Ravi, B\nContoso", "Ravi, B"] };

  it.each(MODES)("a fresh reply and a forward open with their form, and new mail with the full one, in %s",
    async (_m, box, held) => {
      for (const kind of ["reply", "forward"] as const) {
        const inline = composer(seedReply, { a: box });
        await inline.turns.open("a", kind);
        expect(inline.state.text).toBe(held ? `\n\n${held}` : "");
        const full = composer(openingBody, { a: box });
        await full.turns.open("a", kind);
        expect(full.state.text).toBe(held);
      }
      const mail = composer(openingBody, { a: box });
      await mail.turns.open("a", "new");
      expect(mail.state.text).toBe(FULL);
    });

  it("a forward takes the forward form, not the reply form", async () => {
    const c = composer(seedReply, { a: { ...A, reply: FULL } });
    await c.turns.open("a", "forward");
    expect(c.state.text).toBe(`\n\n${SHORT}`);
  });

  it("a mailbox with one form seeds the text of main for each kind", async () => {
    for (const kind of KINDS) {
      const c = composer(seedReply, { a: one(FULL) });
      await c.turns.open("a", kind);
      expect(c.state.text).toBe(`\n\n${FULL}`);
    }
  });

  it("typed text stays, and a failed read seeds nothing", async () => {
    const typed = composer(seedReply, { a: A }, "Hi.");
    await typed.turns.open("a", "reply");
    expect(typed.state.text).toBe("Hi.");
    const failed = composer(seedReply, {});
    await failed.turns.open("a", "reply");
    expect(failed.state.text).toBe("");
  });

  it("reads again for a kept text only", async () => {
    const fresh: boolean[] = [];
    const turns = createSignatureTurns(openingBody, () => {}, async (_id, again = false) => {
      fresh.push(again);
      return A;
    });
    await turns.open("a", "reply", "a", true);
    await turns.open("a", "reply");
    expect(fresh).toEqual([true, false]);
  });

  it.each(MODES)("a From change makes a reply new mail, and back it is a reply, in %s", async (_m, box, held) => {
    for (const seed of [seedReply, openingBody]) {
      const c = composer(seed, { a: box, b: B });
      await c.turns.open("a", "reply");
      expect(await c.turns.change("b")).toBe(true);
      expect(c.state.text.trim()).toBe(B.new);
      expect(await c.turns.change("a")).toBe(true);
      expect(c.state.text.trim()).toBe(held);
    }
    expect(kindFrom("forward", "a", "b")).toBe("new");
    expect(kindFrom("forward", "a", "a")).toBe("forward");
  });

  it("leaves two lines to type in when a reply of `none` gets its first signature", async () => {
    const c = composer(seedReply, { a: forms(""), b: B });
    await c.turns.open("a", "reply");
    await c.turns.change("b");
    expect(c.state.text).toBe(`\n\n${B.new}`);
  });

  it("new mail of a `none` mailbox with no signature stays as the member wrote it", async () => {
    const c = composer(openingBody, { a: forms(""), b: B });
    await c.turns.open("a", "new");
    c.state.text = "Hi.";
    await c.turns.change("b");
    expect(c.state.text).toBe("Hi.");
  });

  it("a slow seed of the old mailbox signs nothing after a From change", async () => {
    for (const seed of [seedReply, openingBody]) {
      const c = composer(seed, { a: A, b: B });
      c.slow.add("a");
      void c.turns.open("a", "reply");
      const moved = c.turns.change("b");
      await c.release("a");
      expect(await moved).toBe(true);
      // The seed did not land, so the change takes it over.
      expect(c.state.text.trim()).toBe(B.new);
    }
  });

  it("a slow seed of a reply writes nothing in the next one, nor after a close", async () => {
    const c = composer(seedReply, { a: A, b: B });
    c.slow.add("a");
    void c.turns.open("a", "reply");
    await c.turns.open("b", "reply");
    await c.release("a");
    expect(c.state.text).toBe(`\n\n${B.reply}`);
    c.state.text = "";
    c.slow.add("a");
    void c.turns.open("a", "reply");
    c.turns.end();
    await c.release("a");
    expect(c.state.text).toBe("");
  });

  it("a change that waits does nothing after a close", async () => {
    const c = composer(seedReply, { a: A, b: B });
    await c.turns.open("a", "reply");
    c.slow.add("b");
    const moved = c.turns.change("b");
    c.turns.end();
    await c.release("b");
    expect(await moved).toBe(false);
    expect(c.state.text).toBe(`\n\n${SHORT}`);
    // The next open starts clean, and the same choice works.
    await c.turns.open("a", "reply");
    expect(await c.turns.change("b")).toBe(true);
  });

  it("A, then B, then A in one wait ends on A", async () => {
    const c = composer(openingBody, { a: A, b: B });
    await c.turns.open("a", "reply");
    c.slow.add("b");
    const toB = c.turns.change("b");
    expect(await c.turns.change("a")).toBe(false);
    await c.release("b");
    expect(await toB).toBe(false);
    expect(c.state.text).toBe(SHORT);
    expect(await c.turns.change("b")).toBe(true);
    expect(c.state.text).toBe(B.new);
  });

  it("A, then B, then A before the first read ends still seeds A", async () => {
    const c = composer(seedReply, { a: A, b: B });
    c.slow.add("a");
    void c.turns.open("a", "reply");
    const toB = c.turns.change("b");
    const back = c.turns.change("a");
    await c.release("a");
    expect([await toB, await back]).toEqual([false, false]);
    expect(c.state.text).toBe(`\n\n${SHORT}`);
  });

  it("A, then B, then C in one wait ends on C, from the text of A", async () => {
    const c = composer(openingBody, { a: A, b: B, c: one("-- C") });
    await c.turns.open("a", "reply");
    c.slow.add("b");
    const toB = c.turns.change("b");
    expect(await c.turns.change("c")).toBe(true);
    await c.release("b");
    expect(await toB).toBe(false);
    expect(c.state.text).toBe("-- C");
  });

  it("the same choice twice, and no choice, read nothing", async () => {
    const c = composer(openingBody, { a: A });
    await c.turns.open("a", "reply");
    expect(await c.turns.change("a")).toBe(false);
    expect(await c.turns.change("")).toBe(false);
    expect(c.state.reads).toEqual(["a"]);
  });

  it("the card and the label strip an earlier form, and a sentence stays (SG-3d)", () => {
    for (const now of [forms(SHORT), one("Asha, by hand")]) {
      const box: SignatureForms = { ...now, earlier: ["Asha Rao\nLead"] };
      expect(stripSignature("Hi.\n\nAsha Rao\nLead", box)).toBe("Hi.");
      const two = "I wrote:\n\nAsha Rao\nLead\n\nIt holds.";
      expect(stripSignature(`${two}\n\nAsha Rao\nLead`, box)).toBe(two);
      expect(stripSignature("Please ask Asha Rao\nLead", box)).toBe("Please ask Asha Rao\nLead");
      expect(heldSignature("Please ask Asha Rao\nLead", box)).toBe("");
    }
  });

  it("the card of a stored draft strips each of the three forms (decision 11)", () => {
    const three: SignatureForms = { ...A, held: [FULL, SHORT, "Ravi (old, pasted)"] };
    for (const form of three.held) expect(stripSignature(signed(form), three)).toBe("Hi Ravi.");
  });
});
