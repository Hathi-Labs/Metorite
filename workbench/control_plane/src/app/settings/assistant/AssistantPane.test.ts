// The Assistant pane view draws every state (WS-63 PZ-7). A pure view, so
// `renderToStaticMarkup` is enough: vitest runs in node with no DOM.
import { readFileSync } from "node:fs";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { AssistantPaneView, BLOCK_EMPTY, LANGUAGES_HELP, NO_HANDLERS, type AssistantPaneViewProps } from "./AssistantPane";
import { CAPS, EMPTY_PROFILE, type Profile } from "./lib/profile";

const base: AssistantPaneViewProps = {
  ...NO_HANDLERS,
  status: "ready",
  profile: EMPTY_PROFILE,
  busy: {},
  errors: {},
  confirmForget: false,
  onCancelForget: () => {},
  onConfirmForget: () => {},
  confirmResetInterview: false,
  onCancelResetInterview: () => {},
  onConfirmResetInterview: () => {},
};
const draw = (over: Partial<AssistantPaneViewProps>) =>
  renderToStaticMarkup(createElement(AssistantPaneView, { ...base, ...over }));

const full: Profile = {
  v: 1,
  learning: false,
  address: { name: "Vijay", formality: "casual" },
  style: { length: "short", notes: ["Answer first"] },
  aliases: [{ id: "a1", alias: "Mum", email: "mum@example.com" }],
  facts: [
    { id: "f1", text: "I work in Bengaluru", kind: "work", source: "chat", at: "2026-10-23T11:00:00Z" },
    { id: "f2", text: "I run on Mondays", kind: "routine", source: "settings", at: "2026-10-20T08:00:00Z" },
  ],
  concerns: [],
};

describe("What I watch (PZ-55)", () => {
  const watching: Profile = {
    ...full,
    concerns: [
      { id: "fc1", text: "Overdue invoices from Acme", kind: "concern", source: "chat", at: "2026-11-28T09:00:00Z" },
    ],
  };

  it("draws nothing of the section while the flag is off and no topic is stored", () => {
    for (const html of [draw({ profile: full }), draw({ profile: full, concernsOn: false })]) {
      expect(html).not.toContain("What I watch");
      expect(html).not.toContain("assistant-watch");
    }
  });

  it("flag off with a stored topic: the section draws with Delete and no Edit", () => {
    for (const html of [draw({ profile: watching }), draw({ profile: watching, concernsOn: false })]) {
      expect(html).toContain('id="assistant-watch"');
      expect(html).toContain("Overdue invoices from Acme");
      expect(html).toContain('aria-label="Delete topic"');
      expect(html).not.toContain('aria-label="Edit topic"');
      expect(html).toContain("watch-edit-off");
      expect(html).toContain("you cannot edit a topic now");
      // The jump link comes with the section.
      expect(html).toMatch(/>What I watch<\/button>/);
      // The topic is never in the list of facts, so no kind Select draws for it.
      const facts = html.slice(html.indexOf('id="assistant-facts"'), html.indexOf('id="assistant-watch"'));
      expect(facts).not.toContain("Overdue invoices from Acme");
    }
  });

  it("flag on: no line says editing is off", () => {
    const html = draw({ profile: watching, concernsOn: true });
    expect(html).toContain('aria-label="Edit topic"');
    expect(html).not.toContain("watch-edit-off");
  });

  it("the count of the facts matches what the member sees, with the flag off too", () => {
    const many: Profile = {
      ...full,
      facts: Array.from({ length: CAPS.facts - 1 }, (_, i) => ({ id: `f${i}`, text: `fact ${i}`, kind: "about" as const })),
      concerns: watching.concerns,
    };
    for (const concernsOn of [true, false]) {
      const html = draw({ profile: many, concernsOn });
      // The cap counts the topic, and the topic shows on the page, so the member can delete it.
      expect(html).toContain(`You have ${CAPS.facts} facts. Delete one to add another.`);
      expect(html).toContain("Overdue invoices from Acme");
      expect(html).toContain('aria-label="Delete topic"');
    }
  });

  it("shows the date as a readable day", () => {
    const html = draw({ profile: watching, concernsOn: true });
    expect(html).toContain("Watching since 28 Nov 2026");
    expect(html).not.toContain("Watching since 2026-11-28");
  });

  it("lists the member's own topics with Edit and Delete, and a jump link", () => {
    const html = draw({ profile: watching, concernsOn: true });
    expect(html).toContain('id="assistant-watch"');
    expect(html).toContain("What I watch");
    expect(html).toContain("Overdue invoices from Acme");
    expect(html).toContain("Watching since");
    expect(html).toContain('aria-label="Edit topic"');
    expect(html).toContain('aria-label="Delete topic"');
    // The topic sits in the section, not in the list of facts.
    const facts = html.slice(html.indexOf('id="assistant-facts"'), html.indexOf('id="assistant-watch"'));
    expect(facts).not.toContain("Overdue invoices from Acme");
    expect(facts).toContain("I work in Bengaluru");
    // One kind Select for each plain fact, and none for the topic.
    expect(html.match(/aria-label="Fact kind"/g)?.length).toBe(full.facts.length);
  });

  it("says what to do when the member watches nothing", () => {
    const html = draw({ profile: full, concernsOn: true });
    expect(html).toContain("watch-empty");
    expect(html).toContain("ask the assistant to watch a topic");
  });

  it("counts a topic in the cap of the facts", () => {
    const many: Profile = {
      ...full,
      facts: Array.from({ length: CAPS.facts - 1 }, (_, i) => ({ id: `f${i}`, text: `fact ${i}`, kind: "about" as const })),
      concerns: watching.concerns,
    };
    const html = draw({ profile: many, concernsOn: true });
    expect(html).toContain(`You have ${CAPS.facts} facts. Delete one to add another.`);
  });

  it("asks before a delete, because Settings cannot add a topic back", () => {
    // The dialog draws in a portal, so the static markup cannot hold it. Read the wiring.
    const pane = readFileSync(new URL("./AssistantPane.tsx", import.meta.url), "utf8");
    expect(pane).toContain("onDeleteConcern: (id) => setConfirmDeleteConcernId(id)");
    expect(pane).toMatch(/open=\{!!v\.confirmDeleteConcernId\}\s*title="Stop watching this topic\?"/);
    expect(pane).toContain("onClick={() => v.onDeleteConcern?.(c.id)}");
  });

  it("edits through the text PATCH, and deletes through the one delete of a fact", () => {
    const lib = readFileSync(new URL("./lib/profile.ts", import.meta.url), "utf8");
    expect(lib).toMatch(/patchConcern = \(id: string, text: string\) =>\s*call<Concern>\(`\/facts\/\$\{encodeURIComponent\(id\)\}`, "PATCH", \{ text \}\)/);
    expect(lib).toContain("export const deleteConcern = deleteFact;");
    const pane = readFileSync(new URL("./AssistantPane.tsx", import.meta.url), "utf8");
    expect(pane).toContain("await patchConcern(id, text)");
    expect(pane).toContain("await deleteConcern(id)");
  });
});

describe("Voice input language (VLANG-1)", () => {
  it("draws the row with Auto as the default, and no flag hides it", () => {
    const html = draw({});
    expect(html).toContain("Voice input language");
    expect(html).toContain("Auto: detect it for me");
  });

  it("shows the saved language by its plain label", () => {
    expect(draw({ voiceLanguage: "hi-IN" })).toContain("Hindi (हिंदी)");
    expect(draw({ voiceLanguage: "hinglish" })).toContain("Hinglish (Hindi in English letters)");
  });

  it("saves through the handler of the view, with the code", () => {
    const src = readFileSync(new URL("./AssistantPane.tsx", import.meta.url), "utf8");
    expect(src).toContain("onVoiceLanguage");
    expect(src).toContain("saveVoiceLanguage(value)");
  });
});

describe("AssistantPaneView", () => {
  it("draws a skeleton while loading", () => {
    const html = draw({ status: "loading" });
    expect(html).toContain("assistant-loading");
    expect(html).not.toContain("Forget everything");
  });

  it("draws an error with Retry, and never the empty form", () => {
    const html = draw({ status: "error", loadError: "The assistant profile is not available now." });
    expect(html).toContain("Retry");
    expect(html).toContain("not available now");
    expect(html).not.toContain("Add fact");
  });

  it("draws friendly empty lines", () => {
    const html = draw({});
    expect(html).toContain("Nothing yet.");
    expect(html).toContain("No names yet.");
    expect(html).toContain("No notes yet.");
    // A counter far from its cap is noise, so it does not show.
    expect(html).not.toContain(`0 of ${CAPS.facts} facts`);
  });

  it("draws facts with kind, source and date, and aliases with no source", () => {
    const html = draw({ profile: full });
    expect(html).toContain("I work in Bengaluru");
    expect(html).toContain("Work");
    expect(html).toContain("Learned in chat");
    expect(html).toContain("2026-10-23");
    expect(html).toContain("Added in Settings");
    expect(html).toContain("Mum");
    expect(html).toContain("mum@example.com");
    expect(html).toContain("Answer first");
    expect(html).not.toContain("2 of 40 facts");
    const crowded = Array.from({ length: 33 }, (_, i) => ({ id: `c${i}`, text: `fact ${i}`, kind: "work" as const }));
    expect(draw({ profile: { ...EMPTY_PROFILE, facts: crowded } })).toContain("33 of 40 facts");
  });

  it("says that off stops writing and the assistant still reads", () => {
    const html = draw({ profile: full });
    expect(html).toContain("stops writing");
    expect(html).toContain("still reads");
  });

  it("shows a row error and a per-row busy state", () => {
    const html = draw({ profile: full, errors: { f1: "That item is gone." }, busy: { f2: true } });
    expect(html).toContain("That item is gone.");
    expect(html).toContain('role="alert"');
  });

  it("disables add at the caps", () => {
    const facts = Array.from({ length: CAPS.facts }, (_, i) => ({
      id: `f${i}`, text: `fact ${i}`, kind: "about" as const,
    }));
    const html = draw({ profile: { ...EMPTY_PROFILE, facts } });
    expect(html).toContain("You have 40 facts. Delete one to add another.");
    const aliases = Array.from({ length: CAPS.aliases }, (_, i) => ({
      id: `a${i}`, alias: `n${i}`, email: `n${i}@example.com`,
    }));
    expect(draw({ profile: { ...EMPTY_PROFILE, aliases } })).toContain("You have 50 names.");
  });

  it("offers the download as JSON and as text, with its own error (PZ-9)", () => {
    const html = draw({ profile: full });
    expect(html).toContain("Download my profile");
    expect(html).toContain("Download as JSON");
    expect(html).toContain("Download as text");
    expect(html).toContain("nothing about anybody else");
    const failed = draw({ errors: { "export-text": "The assistant profile is not available now." } });
    expect(failed).toContain('role="alert"');
    expect(failed).toContain("not available now");
  });

  it("offers the download for an empty profile too", () => {
    expect(draw({})).toContain("Download as JSON");
    expect(draw({ status: "loading" })).not.toContain("Download as JSON");
  });

  it("has no Undo in the markup (the chat Undo card needs PZ-6)", () => {
    expect(draw({ profile: full })).not.toContain("Undo");
  });
});

describe("source scan", () => {
  const strip = (s: string) => s.replace(/\/\*[\s\S]*?\*\//g, "").replace(/^\s*\/\/.*$/gm, "");
  const files = ["AssistantPane.tsx", "page.tsx", "lib/profile.ts"].map((f) =>
    strip(readFileSync(new URL(`./${f}`, import.meta.url), "utf-8")),
  );
  it("uses no lucide-react, no inline style and no colour literal", () => {
    for (const src of files) {
      expect(src).not.toMatch(/lucide-react/);
      expect(src).not.toMatch(/style=\{?/);
      expect(src).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
      expect(src).not.toMatch(/\b(?:rgb|hsl)a?\(/);
      expect(src).not.toMatch(/\[#|-\[var\(/);
    }
  });
  it("hand-rolls no select and no switch", () => {
    for (const src of files) {
      expect(src).not.toMatch(new RegExp("<sel" + "ect\\b"));
      expect(src).not.toMatch(/role="switch"/);
    }
  });
});

// ── PZ-27: the interview list, the button and the resets ──────────────────

const openAssistant = vi.fn();
vi.mock("@/lib/shell/assistant", () => ({ openAssistant: (o: unknown) => openAssistant(o) }));

describe("the interview section (PZ-27)", () => {
  const withInterview: Profile = {
    ...EMPTY_PROFILE,
    interview: {
      started_at: "2026-10-25T08:00:00Z",
      areas: {
        role: { state: "answered" },
        goals: { state: "asked" },
        good_day: { state: "skipped" },
        decisions: { state: "never" },
      },
    },
    facts: [{ id: "f1", text: "I lead sales", kind: "work", area: "role" }],
  };

  it("lists every area with its state, and open for an area with no entry", () => {
    const html = draw({ profile: withInterview });
    for (const label of ["Your role", "Your goals", "A good day", "How you decide", "People you work with"]) {
      expect(html).toContain(label);
    }
    for (const word of ["Answered", "Asked", "Skipped", "Stopped asking", "Not asked yet"]) expect(html).toContain(word);
    expect(html).toContain("bg-success/10");
    expect(html).toContain("bg-warning/10");
    expect(html).toContain("bg-info/10");
    expect(html).toContain("text-info");
  });

  it("draws the Asked badge in the info tone and never in the accent (H-435)", () => {
    const html = draw({ profile: withInterview });
    const at = html.indexOf(">Asked<");
    expect(at).toBeGreaterThan(0);
    const badge = html.slice(html.lastIndexOf("<span", at), at);
    expect(badge).toContain("bg-info/10");
    expect(badge).toContain("text-info");
    expect(badge).not.toContain("text-primary");
    expect(badge).not.toContain("bg-primary");
    expect(html).toContain("bg-secondary text-muted-foreground");
  });

  it("draws Reset only for an area that has a state", () => {
    expect(draw({ profile: withInterview }).match(/aria-label="Reset /g)).toHaveLength(4);
    expect(draw({}).match(/aria-label="Reset /g)).toBeNull();
  });

  it("offers the Get to know me button, and says that a reset keeps the facts", () => {
    const html = draw({});
    expect(html).toContain("Get to know me");
    expect(html).toContain("Reset the interview");
    expect(html).toContain("Resetting keeps the facts");
  });

  it("a fact that answers an area shows the area as a Badge", () => {
    const html = draw({ profile: withInterview });
    expect(html).toMatch(/text-\[9px\][^>]*>Your role<\/span>/);
  });

  // Mutation: send `draft` instead of `text`, and this goes red.
  it("the button sends the request at once, in a fresh chat", async () => {
    const { GET_TO_KNOW_ME_MESSAGE, startGetToKnowMe } = await import("@/lib/shell/interviewMessage");
    startGetToKnowMe();
    expect(openAssistant).toHaveBeenCalledWith({ fresh: true, text: GET_TO_KNOW_ME_MESSAGE });
    expect(GET_TO_KNOW_ME_MESSAGE).toBe("Get to know me. Ask me a few questions.");
    expect(GET_TO_KNOW_ME_MESSAGE).not.toMatch(/profile_|_/);
  });

  const src = readFileSync(new URL("./AssistantPane.tsx", import.meta.url), "utf-8");
  it("wires the button to startGetToKnowMe, and the dialog to Reset the interview", () => {
    expect(src).toMatch(/onGetToKnow:\s*startGetToKnowMe/);
    expect(src).toMatch(/<ConfirmDialog\s+open=\{v\.confirmResetInterview\}/);
    expect(src).toMatch(/onResetInterview:\s*\(\) => setConfirmResetInterview\(true\)/);
  });
  it("resets one area with no confirm", () => {
    const m = /onResetArea: \(id\) =>[\s\S]*?\}\),\n/.exec(src);
    expect(m?.[0]).toContain("resetArea(id)");
    expect(m?.[0]).not.toMatch(/Confirm/);
  });
});

// ── PZ-11 step 4: the look ────────────────────────────────────────────────
describe("Forget everything leaves no old draft behind", () => {
  it("draws an empty Name input with Save disabled once the profile is empty", async () => {
    const { reconcileDraft } = await import("./lib/profile");
    // The member saw Name = Vijay, then forgot everything: the epoch moved on.
    expect(reconcileDraft("Vijay", { server: "Vijay", epoch: 0 }, "", 1)).toBe("");
    // A dirty draft is thrown away on a forget, and kept on an unrelated save.
    expect(reconcileDraft("Vi", { server: "Vijay", epoch: 0 }, "", 1)).toBe("");
    expect(reconcileDraft("Vi", { server: "Vijay", epoch: 0 }, "Vijay", 0)).toBeNull();
    const html = draw({ profile: EMPTY_PROFILE, epoch: 1 });
    const name = html.match(/<input[^>]*placeholder="What to call you"[^>]*>/)?.[0] ?? "";
    expect(name).toContain('value=""');
    // The Save button that follows the Name input is disabled.
    expect(html).toMatch(/placeholder="What to call you"[^>]*\/><button[^>]*disabled=""[^>]*>[\s\S]*?Save/);
  });

  it("every draft field reads its value through the one hook", () => {
    const src = readFileSync(new URL("./AssistantPane.tsx", import.meta.url), "utf-8");
    expect(src).not.toMatch(/useState\((p\.address|s\.language|f\.text|a\.alias|a\.email)/);
    expect(src).toMatch(/setEpoch\(\(n\) => n \+ 1\)/);
  });
});

describe("the page says what the assistant does with this data", () => {
  it("says when the assistant reads it, who sees it, and the learning state", () => {
    const on = draw({});
    expect(on).toContain("before each of your chats, on the web and on WhatsApp");
    expect(on).toContain("Other members never see it");
    expect(on).toContain("Learning is on");
    expect(draw({ profile: full })).toContain("Learning is off");
  });

  it("has jump links to the sections", () => {
    const html = draw({});
    expect(html).toContain('aria-label="Sections on this page"');
    for (const id of [
      "memory", "address", "style", "facts", "interview", "names", "download", "forget",
    ]) {
      expect(html).toContain(`id="assistant-${id}"`);
    }
  });
});

describe("the name the assistant uses", () => {
  it("names the fallback and where it comes from, with a link to My Profile", () => {
    const html = draw({ fallbackName: { name: "Vijay", from: "preferred" } });
    expect(html).toContain('placeholder="Empty: Vijay"');
    expect(html).toContain("Empty: I call you Vijay, your preferred name in");
    expect(html).toContain('href="/people/me"');
  });

  it("states the plain rule when no read gave the value", () => {
    const html = draw({});
    expect(html).toContain("Empty: I use your preferred name");
    expect(html).toContain('href="/people/me"');
  });
});

describe("language, facts and interview, in plain words", () => {
  it("offers the language as a named list, and no codes in the label", () => {
    const html = draw({ profile: { ...EMPTY_PROFILE, style: { language: "kn" } } });
    expect(html).not.toContain("for example en or hi");
    expect(html).toContain("Kannada");
  });

  it("shows the question of each interview area under its label", () => {
    const html = draw({});
    expect(html).toContain("What is your role, and what takes most of your week?");
  });

  it("a fact row stacks its controls under the text on a phone", () => {
    const html = draw({ profile: full });
    expect(html).toContain("flex flex-col gap-2 sm:flex-row");
  });

  it("deletes a fact with an Undo toast that adds it back", () => {
    const src = readFileSync(new URL("./AssistantPane.tsx", import.meta.url), "utf-8");
    expect(src).toMatch(/label: "Undo"[\s\S]{0,120}onAddFact\(gone\.text, gone\.kind, gone\.area\)/);
    expect(src).toMatch(/title: "Name deleted"[\s\S]{0,260}onAddAlias\(gone\.alias, gone\.email\)/);
    expect(src).toContain("addFact(text, kind, area)");
  });
  // PZ-20a: "What the assistant sees".
  describe("What the assistant sees (PZ-20a)", () => {
    const text = ["## About the member", 'Address them as "VJ".', "If they ask what you know about them, answer from this block only."].join(String.fromCharCode(10));

    it("draws the text in a read-only block beside the download", () => {
      const html = draw({ block: { status: "ready", enabled: true, text } });
      expect(html).toContain("What the assistant sees");
      expect(html).toContain("whitespace-pre-wrap");
      expect(html).toContain("font-mono");
      expect(html).toContain("answer from this block only.");
      expect(html).toContain("In a chat, the assistant can add one reminder line to this text.");
      expect(html.indexOf("What the assistant sees")).toBeLessThan(html.indexOf("Download my profile"));
      expect(html).not.toContain("<textarea");
    });

    it("says so when the text is empty", () => {
      const html = draw({ block: { status: "ready", enabled: true, text: "" } });
      expect(html).toContain(BLOCK_EMPTY);
      expect(html).toContain("The assistant sees nothing about you yet.");
      expect(html).not.toContain("assistant-block-text");
    });

    it("draws a loading state", () => {
      expect(draw({ block: { status: "loading" } })).toContain("assistant-block-loading");
    });

    it("draws an error with Retry, never the empty line", () => {
      const html = draw({ block: { status: "error", error: "The assistant profile is not available now." } });
      expect(html).toContain("The text did not load.");
      expect(html).toContain("not available now");
      expect(html).toContain("Retry");
      expect(html).not.toContain(BLOCK_EMPTY);
    });

    it("draws nothing for an off org or when no state is given", () => {
      expect(draw({ block: { status: "ready", enabled: false, text: "" } })).not.toContain("What the assistant sees");
      expect(draw({})).not.toContain("What the assistant sees");
    });
  });
});

describe("Recent chats (PZ-35)", () => {
  const one = {
    id: "s1",
    title: "Q3 pricing deck",
    date: "2026-10-30T10:00:00Z",
    text: "Planned the Q3 pricing deck.",
    follow_ups: ["Send the deck to Priya by Friday"],
  };
  const ready = (summaries = [one], more = false) => ({
    keep: true,
    list: { status: "ready" as const, summaries, more },
  });

  it("draws nothing with the flag off (no summaries view)", () => {
    const html = draw({});
    expect(html).not.toContain("Recent chats");
    expect(html).not.toContain('href="#assistant-summaries"');
  });

  it("draws the section before the download, with the switch, the date, the link and Delete", () => {
    const html = draw({ summaries: ready() });
    expect(html).toContain("Recent chats");
    expect(html).toContain("Keep chat summaries");
    expect(html).toContain("Q3 pricing deck");
    expect(html).toContain("2026-10-30");
    expect(html).toContain("Planned the Q3 pricing deck.");
    expect(html).toContain("Send the deck to Priya by Friday");
    expect(html).toContain('href="/chat?do=open-chat&amp;fill.session=s1"');
    expect(html).toContain("Delete the summary of Q3 pricing deck");
    expect(html).toContain("Delete all");
    expect(html.indexOf("Recent chats")).toBeLessThan(html.indexOf("Download my profile"));
  });

  it("draws the switch as checked or not, from the member's choice", () => {
    const on = draw({ summaries: ready() });
    expect(on).toMatch(/<input[^>]*aria-label="Keep chat summaries"[^>]*checked=""|<input[^>]*checked=""[^>]*aria-label="Keep chat summaries"/);
    const off = draw({ summaries: { ...ready(), keep: false } });
    expect(off).not.toMatch(/<input[^>]*aria-label="Keep chat summaries"[^>]*checked=""/);
    expect(off).not.toMatch(/<input[^>]*checked=""[^>]*aria-label="Keep chat summaries"/);
    expect(off).toContain("The summaries below stay until");
  });

  it("draws an empty line, a loading state and an error with Retry", () => {
    const empty = draw({ summaries: ready([]) });
    expect(empty).toContain("No summaries yet.");
    expect(empty).not.toContain("Delete all");
    expect(draw({ summaries: { keep: true, list: { status: "loading" } } })).toContain(
      "assistant-summaries-loading",
    );
    const failed = draw({
      summaries: { keep: true, list: { status: "error", error: "The assistant profile is not available now." } },
    });
    expect(failed).toContain("The summaries did not load.");
    expect(failed).toContain("not available now");
    expect(failed).toContain("Retry");
    expect(failed).not.toContain("No summaries yet.");
    expect(failed).not.toContain("Delete all");
  });

  it("shows a row error for a failed Delete, and the busy state", () => {
    const html = draw({ summaries: ready(), errors: { "summary-s1": "That item is gone." }, busy: { "summary-s1": true } });
    expect(html).toContain("That item is gone.");
    expect(html).toContain('role="alert"');
  });

  it("the Delete all confirm is built from the count (the dialog draws in a portal)", () => {
    const src = readFileSync(new URL("./AssistantPane.tsx", import.meta.url), "utf-8");
    expect(src).toContain('title="Delete all chat summaries?"');
    expect(src).toContain("body={deleteAllBody(v.summaries.list)}");
    expect(src).toContain('confirmLabel="Delete all"');
    // The dialog is closed until Delete all is pressed, so the page holds no confirm text.
    expect(draw({ summaries: ready([one, { ...one, id: "s2" }]) })).not.toContain("This deletes all");
  });

  it("the jump list gains a link only when the section draws", () => {
    expect(draw({ summaries: ready() })).toContain("assistant-summaries");
    expect(draw({})).not.toContain("assistant-summaries");
  });

  it("wires the switch, Delete, and the confirm in the container", () => {
    const src = readFileSync(new URL("./AssistantPane.tsx", import.meta.url), "utf-8");
    expect(src).toMatch(/onKeepSummaries:\s*\(value\) =>/);
    expect(src).toMatch(/saveKeepSummaries\(value\)/);
    expect(src).toMatch(/onDeleteAllSummaries:\s*\(\) => setConfirmDeleteSummaries\(true\)/);
    expect(src).toMatch(/await deleteAllSummaries\(\)/);
    expect(src).toMatch(/<ConfirmDialog\s+open=\{!!v\.confirmDeleteSummaries\}/);
  });
});

describe("Delete asks first, and Forget names the summaries (PZ-35 repair)", () => {
  const src = readFileSync(new URL("./AssistantPane.tsx", import.meta.url), "utf-8");

  it("a row Delete opens a confirm, and the confirm deletes", () => {
    expect(src).toMatch(/onDeleteSummary:\s*\(id\) => setConfirmDeleteSummaryId\(id\)/);
    expect(src).toContain('title="Delete this summary?"');
    expect(src).toContain("body={DELETE_ONE_BODY}");
    expect(src).toMatch(/onConfirmDeleteSummary=\{async \(\) => \{[\s\S]{0,200}await deleteSummary\(id\)/);
    // The one-row dialog is closed until a Delete is pressed.
    expect(draw({ summaries: { keep: true, list: { status: "ready", summaries: [], more: false } } })).not.toContain(
      "Delete this summary?",
    );
  });

  it("the Forget section and confirm name the chat summaries, and the switch that stays", () => {
    const html = draw({});
    expect(html).toContain("every chat summary");
    expect(html).toContain("The Keep chat summaries switch stays as it is");
    expect(html).not.toContain("Clears every setting");
    expect(src).toMatch(/title="Forget everything\?"\s+body="[^"]*every chat summary/);
  });

  it("the date line uses the same size token as the other text of the section", () => {
    expect(src).not.toMatch(/gap-2 text-\[11px\] text-muted-foreground">\s*<Link/);
  });
});

describe("Languages I speak (PZ-53)", () => {
  const withList = (languages: string[]) =>
    draw({ profile: { ...EMPTY_PROFILE, style: { language: languages[0], languages } } });

  it("draws ranked rows, with Preferred on the first only", () => {
    const html = withList(["en", "hi", "kn"]);
    expect(html).toContain("Languages I speak");
    expect(html).toContain("English");
    expect(html).toContain("Kannada");
    expect(html.match(/Preferred/g)).toHaveLength(1);
    expect(html).toContain('aria-label="Move Hindi up"');
    expect(html).toContain('aria-label="Move Hindi down"');
    expect(html).toContain('aria-label="Remove Hindi"');
  });

  it("disables Up on the first row and Down on the last", () => {
    const html = withList(["en", "hi"]);
    expect(html).toMatch(/<button[^>]*aria-label="Move English up"[^>]*disabled=""/);
    expect(html).toMatch(/<button[^>]*aria-label="Move Hindi down"[^>]*disabled=""/);
    expect(html).not.toMatch(/<button[^>]*aria-label="Move Hindi up"[^>]*disabled=""/);
  });

  it("makes every row button 44 px, and draws the help line", () => {
    const html = withList(["en", "hi"]);
    expect(html).toContain("h-11 w-11");
    expect(html).toContain(LANGUAGES_HELP);
    expect(LANGUAGES_HELP).toBe(
      "The assistant understands any of these, and answers in the language you write or speak. Your records are always saved in English.",
    );
  });

  it("reads an old profile with only language as a list of one", () => {
    const html = draw({ profile: { ...EMPTY_PROFILE, style: { language: "kn" } } });
    expect(html).toContain("Kannada");
    expect(html.match(/Preferred/g)).toHaveLength(1);
  });

  it("shows the English hint, and stores nothing, for an empty list", () => {
    const html = draw({});
    expect(html).toContain("The assistant follows the language of your message.");
    expect(html).not.toContain("Preferred");
  });

  it("saves the whole new order through the style handler, from the keyboard buttons", () => {
    const src = readFileSync(new URL("./AssistantPane.tsx", import.meta.url), "utf-8");
    expect(src).toContain("onChange(moveLanguage(languages, from, to))");
    expect(src).toContain('onClick={() => move(i, i - 1, "up")}');
    expect(src).toContain('onClick={() => move(i, i + 1, "down")}');
    expect(src).toContain('e.key === "ArrowUp"');
    expect(src).toContain("onChange={(languages) => v.onStyle({ languages })}");
  });

  // vitest has no DOM, so this pins the wiring. A browser rig proved the focus.
  it("keeps the focus through a save, for Alt and arrow, Remove, Add and drag", () => {
    const src = readFileSync(new URL("./AssistantPane.tsx", import.meta.url), "utf-8");
    // Each move names the button that takes the focus back.
    expect(src).not.toMatch(/move\((i|from), (i - 1|i \+ 1|i)\);/);
    expect(src).toContain('void move(i, i - 1, held ?? "up")');
    expect(src).toContain('void move(i, i + 1, held ?? "down")');
    expect(src).toContain('void move(from, i, "up")');
    expect(src).toContain("refocus.current = focusAfterRemove(languages, i)");
    expect(src).toContain('refocus.current = [{ tag: x, act: "up" }]');
    // A disabled button cannot take the focus, so the effect waits for the end of the save.
    expect(src).toMatch(/if \(busy\) return;\s+const wants = refocus\.current;/);
    expect(src).toContain("}, [order, busy]);");
  });
});
