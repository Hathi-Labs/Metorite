// SGN-4d-2 (task 6947): the two calls of the join screen, its acts and its words.
// The component is in `components/onboarding/joinCompany.test.tsx`, and the
// browser is in `e2e/join-company.spec.ts`.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { FIRST_STATE, joinActs, pressJoin, readCompanies, staysWhenInvited, wordCopy, type JoinState, type PressWord } from "./joinCompany";

const ACME = { id: "org-1", name: "Acme Labs", owner: "priya@acme.example", members: 12 };
const BETA = { id: "org-2", name: "Beta", owner: "b@acme.example", members: 1 };
const net = vi.fn();
const says = (body: unknown, status = 200) => net.mockImplementation(async () => Response.json(body, { status }));

beforeEach(() => {
  net.mockReset();
  vi.stubGlobal("fetch", net);
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const FAULTS: [string, () => unknown][] = [
  ["a 503 of the server", () => says({ answer: "could-not-check", join: "could-not-check" }, 503)],
  ["a 401", () => says({ answer: "none", join: "open" }, 401)],
  ["a 500 with a good body", () => says({ answer: "none", join: "open" }, 500)],
  ["no network", () => net.mockRejectedValue(new TypeError("fetch failed"))],
  ["a page", () => net.mockResolvedValue(new Response("<html>", { status: 200 }))],
  ["null", () => says(null)],
  ["an empty body", () => says({})],
  ["a word that we do not know", () => says({ answer: "maybe", join: "maybe" })],
  ["a word of every object", () => says({ answer: "toString", join: "toString" })],
];

describe("the list", () => {
  it("reads one path, with no body and no cache", async () => {
    says({ answer: "choose", companies: [ACME] });
    expect(await readCompanies()).toEqual({ answer: "choose", companies: [ACME] });
    expect(net.mock.calls[0][0]).toBe("/api/join/companies");
    expect(net.mock.calls[0][1]).toMatchObject({ cache: "no-store" });
    expect(net.mock.calls[0][1].body).toBeUndefined();
  });

  it.each(["none", "off", "sign-in-again"])("passes the word %s", async (answer) => {
    says({ answer });
    expect(await readCompanies()).toEqual({ answer });
  });

  it.each(FAULTS)("says could-not-check for %s", async (_name, fault) => {
    fault();
    expect(await readCompanies()).toEqual({ answer: "could-not-check" });
  });

  it.each([[[]], [undefined], [[ACME, { ...BETA, owner: null }]], [[null]]])("a list that we cannot read is a fault: %j", async (companies) => {
    says({ answer: "choose", companies });
    expect(await readCompanies()).toEqual({ answer: "could-not-check" });
  });
});

const WORDS: PressWord[] = ["open", "seat-waiting", "requested", "ask-admin", "try-again", "not-ready", "not-open", "sign-in-again", "off"];

describe("the press", () => {
  it("sends the company and nothing else", async () => {
    says({ join: "open" });
    await pressJoin("org-1");
    const [path, init] = net.mock.calls[0];
    expect([path, init.method, init.body]).toEqual(["/api/join", "POST", '{"company":"org-1"}']);
  });

  it.each(WORDS)("passes the word %s", async (join) => {
    says({ join });
    expect(await pressJoin("org-1")).toBe(join);
  });

  it.each(FAULTS)("says could-not-check for %s", async (_name, fault) => {
    fault();
    expect(await pressJoin("org-1")).toBe("could-not-check");
  });
});

/** The acts over a state that the test can read. */
function screen(openCompany: () => Promise<void> = async () => {}) {
  let state: JoinState = FIRST_STATE;
  const seen: JoinState[] = [];
  const acts = joinActs((patch) => {
    state = { ...state, ...patch };
    seen.push(state);
  });
  const on = { ...acts, press: (company: typeof ACME) => acts.press(company, openCompany) };
  return { on, seen, now: () => state };
}

describe("the acts", () => {
  it("one read when it opens, and no read after it by itself", async () => {
    vi.useFakeTimers();
    says({ answer: "choose", companies: [ACME, BETA] });
    const s = screen();
    // Strict Mode runs the effect two times.
    await Promise.all([s.on.read(), s.on.read()]);
    expect(s.now()).toEqual({ view: { at: "list" }, companies: [ACME, BETA], busy: null, pressed: false });
    await vi.advanceTimersByTimeAsync(3_600_000);
    expect(net).toHaveBeenCalledTimes(1);
  });

  it("a double press sends one request, also for two companies", async () => {
    let answer: (r: Response) => void = () => {};
    net.mockImplementation(() => new Promise<Response>((r) => { answer = r; }));
    const s = screen();
    const first = s.on.press(ACME);
    const second = s.on.press(ACME);
    const other = s.on.press(BETA);
    expect(s.now().busy).toBe("org-1");
    answer(Response.json({ join: "seat-waiting" }));
    await Promise.all([first, second, other]);
    expect(net).toHaveBeenCalledTimes(1);
    expect(s.now()).toMatchObject({ view: { at: "word", company: ACME, word: "seat-waiting" }, busy: null });
  });

  it("only the word open reads the access again, one time", async () => {
    for (const join of WORDS) {
      const open = vi.fn(async () => {});
      says({ join });
      await screen(open).on.press(ACME);
      expect(open, join).toHaveBeenCalledTimes(join === "open" ? 1 : 0);
    }
  });

  it("a second press recovers an answer that was lost", async () => {
    net.mockRejectedValueOnce(new TypeError("fetch failed"));
    const open = vi.fn(async () => {});
    const s = screen(open);
    await s.on.press(ACME);
    expect(s.now().view).toEqual({ at: "word", company: ACME, word: "could-not-check" });
    expect(wordCopy("could-not-check").act).toBe("press");
    says({ join: "open" });
    await s.on.press(ACME);
    expect(open).toHaveBeenCalledTimes(1);
  });

  it("an access read that fails keeps the word open and an act", async () => {
    says({ join: "open" });
    const s = screen(async () => { throw new Error("unavailable"); });
    await s.on.press(ACME);
    expect(s.now()).toMatchObject({ view: { at: "word", word: "open" }, busy: null });
  });

  it("a fault is never the no-company screen, and only the second one offers to go on", async () => {
    says({}, 503);
    const s = screen();
    await s.on.read();
    expect(s.now().view).toEqual({ at: "fault", again: false });
    await s.on.read();
    expect(s.now().view).toEqual({ at: "fault", again: true });
    expect(s.seen.some((x) => x.view.at === "none")).toBe(false);
    s.on.skip();
    expect(s.now().view).toEqual({ at: "none", note: "unchecked" });
  });

  it.each([["none", null], ["off", null], ["sign-in-again", "sign-in"]])("the answer %s is the no-company screen", async (answer, note) => {
    says({ answer });
    const s = screen();
    await s.on.read();
    expect(s.now().view).toEqual({ at: "none", note });
  });

  it("goes back to the list with no read", async () => {
    says({ answer: "choose", companies: [ACME, BETA] });
    const s = screen();
    await s.on.read();
    says({ join: "ask-admin" });
    await s.on.press(BETA);
    s.on.back();
    expect(s.now()).toMatchObject({ view: { at: "list" }, companies: [ACME, BETA] });
    expect(net).toHaveBeenCalledTimes(2);
  });
});

// The access read of each two minutes says `invited` after a press that wrote an
// invited row. `AccessGate` asks this, and `e2e/join-company.spec.ts` shows it.
describe("the join screen stays for an invited row", () => {
  it("only after a press, and from the start of the press", async () => {
    says({ answer: "choose", companies: [ACME, BETA] });
    const s = screen();
    expect(staysWhenInvited(s.now())).toBe(false);
    await s.on.read();
    expect(staysWhenInvited(s.now())).toBe(false);
    says({ join: "ask-admin" });
    const press = s.on.press(ACME);
    expect(staysWhenInvited(s.now())).toBe(true);
    await press;
    expect(staysWhenInvited(s.now())).toBe(true);
    s.on.back();
    expect(staysWhenInvited(s.now())).toBe(true);
  });

  it("but never on the no-company screen", async () => {
    const s = screen();
    says({ join: "off" });
    await s.on.press(ACME);
    says({ answer: "none" });
    await s.on.read();
    expect(s.now()).toMatchObject({ view: { at: "none" }, pressed: true });
    expect(staysWhenInvited(s.now())).toBe(false);
  });
});

describe("the words", () => {
  const all = [...WORDS, "could-not-check" as const].map((w) => [w, wordCopy(w)] as const);

  it("each word has a title, a next step and an act of its own meaning", () => {
    expect(Object.fromEntries(all.map(([w, c]) => [w, c.act]))).toEqual({
      open: "press", "seat-waiting": "press", requested: "press", "ask-admin": "back", "try-again": "press",
      "not-ready": "press", "not-open": "read", "sign-in-again": "sign-in", off: "read", "could-not-check": "press",
    });
    expect(new Set(all.map(([, c]) => c.title)).size).toBe(all.length);
  });

  it("only the word open says that the person is a member", () => {
    for (const [word, { title, next }] of all) {
      if (word !== "open") expect(title, word).not.toMatch(/member now|welcome|joined/i);
      // The list is of the gateway. No word promises a time or a yes of an admin.
      expect(`${title} ${next}`, word).not.toMatch(/soon|shortly|will (let|approve|add)|—|;/i);
    }
    expect(wordCopy("could-not-check").next).toMatch(/may be a member/);
  });

  it("ask-admin gives no reason, and says who can help", () => {
    const { title, next } = wordCopy("ask-admin");
    expect(`${title} ${next}`).toContain("{owner}");
    expect(`${title} ${next}`).not.toMatch(/removed|suspended|paused|denied|refused/i);
  });

  // `signin_join.word_of` gives these for the row that the person holds, and that
  // can be a row in another company. So none of them says that {name} answered.
  it("a word that can be about another company does not name the one of the press", () => {
    for (const word of ["open", "seat-waiting", "try-again", "could-not-check"] as const) {
      const { title, next } = wordCopy(word);
      expect(`${title} ${next}`, word).not.toMatch(/\{(name|owner)\}/);
    }
    expect(wordCopy("ask-admin").title).not.toContain("{name}");
  });

  it("keeps to short sentences", () => {
    for (const [word, { title, next }] of all) {
      for (const s of [title, ...next.split(/(?<=\.)\s/)]) expect(s.split(/\s+/).length, `${word}: ${s}`).toBeLessThanOrEqual(20);
    }
  });
});
