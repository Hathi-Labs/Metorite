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
 * name a kept body, or the pane names a forward as one.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ getAssistantSettings: vi.fn() }));
vi.mock("./api", () => api);

import {
  appendSignature, getSignatureForms, getSignatureText, heldSignature, moveSignature,
  NO_FORMS, openingBody, stripSignature, type SignatureForms,
} from "./signature";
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
const signed = (form: string) => (form ? `Hi Ravi.\n\n${form}` : "Hi Ravi.");

describe("the read of the forms", () => {
  beforeEach(() => api.getAssistantSettings.mockReset());

  it("takes the three texts from one cached call", async () => {
    api.getAssistantSettings.mockResolvedValue({
      signature: "", signature_text: FULL, signature_text_reply: FULL, signature_text_forward: "",
      signature_texts_held: [FULL, SHORT],
    });
    expect(await getSignatureForms("a-three"))
      .toEqual({ new: FULL, reply: FULL, forward: "", held: [FULL, SHORT] });
    expect(await getSignatureText("a-three")).toBe(FULL);
    expect(api.getAssistantSettings).toHaveBeenCalledTimes(1);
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
    expect(await getSignatureText("a-down")).toBe(FULL);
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
      expect(openingBody(TEXT, box, true)).toBe(TEXT);
    }
    expect(stripSignature(TEXT, f)).toBe(TEXT);
    expect(moveSignature(TEXT, f, home)).toBe(TEXT);
    // One form: the first match that counts goes, and the sentence stays.
    const [call] = TEXT.split("\n");
    expect(moveSignature(TEXT, one(NAME), home)).toBe(`${call}\nAsk for ${home.new}`);
    expect(stripSignature(TEXT, one(NAME))).toBe(`${call}\nAsk for`);
  });

  it("is not a signature when the sentence goes on after it (task 6608)", () => {
    const call = `${NAME} will call you at five.`;
    for (const box of [f, one(NAME)]) {
      expect(heldSignature(call, box)).toBe("");
      expect(openingBody(call, box, true)).toBe(`${call}\n\n${NAME}`);
      expect(openingBody(call, box, false)).toBe(`${call}\n\n${box.new}`);
      expect(stripSignature(call, box)).toBe(call);
      // No old signature is there, so a change of From changes no word.
      expect(moveSignature(call, box, home)).toBe(call);
      // The composer opened with a signature, so that one goes, and only that.
      expect(moveSignature(openingBody(call, box, true), box, home))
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
    expect(openingBody(`Hi.\n\n${QUOTE}`, f, true)).toBe(`Hi.\n\n${NAME}\n\n${QUOTE}`);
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
 *  `test_email_signature_resolver.py` proves `opens` with `_signed_draft`. */
describe.each(cases)("the table of the server: $id", (row) => {
  const layout = (reply: string): SignatureForms =>
    ({ new: row.full, reply, forward: reply, held: [row.full, row.short] });
  const boxes = {
    pasted: one(row.pasted), full: layout(row.full), short: layout(row.short), none: layout(""),
  };
  const opens = row.opens as Record<string, string | undefined>;
  const moves = row.moves as Record<string, string | undefined>;

  it.each(Object.entries(boxes))("%s", (name, box) => {
    for (const [kept, key] of [[true, "kept"], [false, "fresh"]] as const) {
      const want = opens[`${name} ${key}`] ?? row.text;
      expect(openingBody(row.text, box, kept)).toBe(want);
      // The text of the box gets nothing more when it opens again.
      expect(openingBody(want, box, kept)).toBe(want);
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
    expect(openingBody(signed(held), f, true)).toBe(signed(held));
  });

  it.each(MODES)("gives a fresh reply with a form no second one, in %s", (_m, f) => {
    expect(openingBody(signed(FULL), f, false)).toBe(signed(FULL));
    expect(openingBody(signed(SHORT), f, false)).toBe(signed(SHORT));
  });

  it("knows a compact draft after the mode changed to full", () => {
    for (const kept of [true, false]) {
      expect(openingBody(signed(SHORT), forms(FULL), kept)).toBe(signed(SHORT));
    }
  });

  it.each(MODES)("shows the form that the server adds to an unsigned stored reply, in %s",
    (_m, f, held) => {
      expect(openingBody("Hi Ravi.", f, true)).toBe(signed(held));
    });

  it("signs above an Outlook quote that ends in a quote mark, as the server does", () => {
    const quote = "From: Lee\nSent: Monday\n\n> Hi.";
    expect(openingBody(`Yes.\n\n${quote}`, forms(SHORT), true)).toBe(`Yes.\n\n${SHORT}\n\n${quote}`);
    // One form: at the end, as on main. The server puts it above the quote.
    expect(openingBody(`Yes.\n\n${quote}`, one(FULL), true)).toBe(`Yes.\n\n${quote}\n\n${FULL}`);
  });

  it.each(MODES)("seeds a fresh mail with the full form, in %s", (_m, f) => {
    expect(openingBody("", f, false)).toBe(FULL);
  });

  it("opens as before the kinds for a mailbox with one form", () => {
    for (const sig of [FULL, ""]) {
      // No body holds the compact form: a mailbox with a layout has two forms.
      for (const body of ["", "\n\n", "Hi.", "Hi.  \n", signed(FULL), FULL]) {
        for (const kept of [true, false]) {
          expect(openingBody(body, one(sig), kept)).toBe(appendSignature(body, sig));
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
    expect(compose).toContain("openingBody(prev, forms, Boolean(keptBody))");
    for (const src of [compose, detail, read("components/ConversationView.tsx")]) {
      expect(src).not.toContain("appendSignature(");
    }
  });

  it("names a kept body in the pop-out and in a send that comes back", () => {
    expect(detail).toContain(
      'keptBody: draftIdRef.current !== null && replyMode !== "forward" && sameConversation,');
    expect(read("lib/emailStore.ts")).toContain("keptBody: Boolean(p.replyToMessageId),");
    expect(read("page.tsx")).toContain("keptBody={composeDefaults?.keptBody}");
  });

  it("reads the forms again for a kept body", () => {
    expect(compose).toContain("getSignatureForms(from, Boolean(keptBody))");
  });

  it("moves the signature on a change of From", () => {
    for (const src of [compose, detail]) {
      expect(src).toContain("moveSignature(prev, oldForms, newForms)");
    }
  });
});
