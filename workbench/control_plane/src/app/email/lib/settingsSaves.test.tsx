/**
 * Two settings saves of a mailbox keep both changes (task 6954, D-EM-87,
 * `email_app_master_plan.md` §13.9.4a). The real tab runs here, over a fake
 * server that behaves as the PUT with `changed`: it writes only the named
 * settings, and answers the whole stored state.
 */
import { miniDocument, MiniElement, MiniEvent } from "@/lib/testing/miniDom";

import { readFileSync } from "node:fs";
import { act, createElement } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { SettingsTab } from "../components/automation/ai-settings/SettingsTab";
import {
  changedSettings, NOT_CONFIRMED, SETTING_NAMES, withSettings,
} from "./assistantSettings";
import { offerBody, undoBody } from "./followUpOffer";
import { setAutoRun, setDraftReplies } from "./onboarding";
import type { AssistantSettings, AssistantSettingsSave } from "./types";

// The tab draws two `<select>`, and React reads their options.
Object.defineProperty(MiniElement.prototype, "options", {
  configurable: true,
  get(this: MiniElement) { return this.querySelectorAll("option"); },
});

type Settings = AssistantSettings;
interface Put {
  body: AssistantSettingsSave;
  /** The server writes the named settings, and its answer goes out. */
  answer: () => Promise<void>;
  /** The server refuses, or the answer is lost after `commit`. */
  fail: (status?: number, commit?: boolean) => Promise<void>;
}

const server = vi.hoisted(() => ({
  store: {} as Record<string, Record<string, unknown>>,
  puts: [] as unknown[],
  // The answer of "Generate from my sent mail" is lost after the write.
  generateLost: false,
}));

vi.mock("./api", () => {
  const read = async (id: string) => ({ ...server.store[id] });
  const write = (body: Record<string, unknown>) => {
    const id = body.account_id as string;
    for (const name of body.changed as string[]) server.store[id][name] = body[name];
    return { ...server.store[id] };
  };
  const save = (body: Record<string, unknown>) =>
    new Promise((resolve, reject) => {
      // A held answer carries the state at the time of ITS write.
      let held: unknown = null;
      server.puts.push({
        body,
        commit: () => { held = write(body); },
        answer: () => resolve(held ?? write(body)),
        fail: (status?: number, commit?: boolean) => {
          if (commit) write(body);
          reject(Object.assign(new Error("Refused by the server."), { status }));
        },
      });
    });
  const none = async () => [];
  return {
    getAssistantSettings: vi.fn(read),
    saveAssistantSettings: vi.fn(save),
    getVoiceProfile: async () => null,
    // The route stores the style at once.
    generateWritingStyle: async (id: string) => {
      server.store[id].writing_style = "Generated.";
      if (server.generateLost) throw Object.assign(new Error("Failed to fetch"), {});
      return { writing_style: "Generated." };
    },
    getAlwaysCopy: async () => ({ rules: [], version: "1" }),
    listColdSenders: async () => [],
    listRules: async () => [{ name: "Newsletter" }],
    getSignatureSettings: none,
    getMyProfile: none,
  };
});
// The signature window reads two other stores. A button stands for its Save.
vi.mock("../components/SignatureSetup", async () => {
  const react = await import("react");
  return {
    SignatureSetup: ({ onSaveHtml }: { onSaveHtml: (html: string) => Promise<unknown> }) =>
      react.createElement("button", { onClick: () => void onSaveHtml("<p>New</p>") }, "Save signature"),
  };
});
vi.mock("./signature", () => ({
  dropSignatureForms: () => {}, refreshSignatureForms: async () => {},
}));

const A = "a0000000-0000-4000-8000-000000000001";
const B = "b0000000-0000-4000-8000-000000000002";
const stored = (account_id: string): Settings => ({
  account_id, about: "", signature: "", signature_text: "", auto_run: false,
  auto_run_chosen: false, cold_email_blocker: "OFF", digest_frequency: "OFF",
  personal_instructions: "", writing_style: "", learned_writing_style: "",
  draft_replies: false, follow_up_days: 0, draft_confidence: "ALL_EMAILS",
  follow_up_awaiting_days: 0, follow_up_needs_reply_days: 0, follow_up_auto_draft: false,
  digest_categories: [], digest_day_of_week: 1, digest_time_of_day: "09:00",
  digest_send_to_email: true, morning_brief_enabled: false, multi_rule_execution: false,
  sensitive_data_protection: false, org_domains: [], insights_enabled: false,
  insights_available: true, own_domain: "acme.test",
} as unknown as Settings);

let root: Root;
let box: MiniElement;
const puts = () => server.puts as (Put & { commit: () => void })[];
const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
async function show(accountId: string) {
  await act(async () => root.render(createElement(SettingsTab, { accountId })));
  await settle();
}
const all = (selector: string) => miniDocument.querySelectorAll(selector);
const button = (words: string) =>
  all("button").find((b) => b.textContent.trim() === words)!;
/** The card of one setting: its heading, then the control beside it. */
const card = (title: string) => {
  // miniDom reads no tag with a digit, so the headings come from their parents.
  const heading = all("div").flatMap((d) => d.childNodes as MiniElement[])
    .find((n) => n.localName === "h3" && n.textContent === title)!;
  return heading.parentElement!.parentElement!;
};
const toggle = (title: string) => card(title).querySelector('[role="switch"]')!;
const on = (title: string) => toggle(title).getAttribute("aria-checked") === "true";
const press = (el: MiniElement) => act(async () => { el.press(); });
const answer = async (put: Put) => { await act(async () => { await put.answer(); }); await settle(); };
const fail = async (put: Put, status?: number, commit?: boolean) => {
  await act(async () => { await put.fail(status, commit); });
  await settle();
};
const text = () => miniDocument.body.textContent;

const THREE = ["Auto draft replies", "Multi-rule execution", "Sensitive data protection"];

beforeEach(async () => {
  server.store = { [A]: { ...stored(A) }, [B]: { ...stored(B) } };
  server.puts = [];
  server.generateLost = false;
  box = miniDocument.createElement("div");
  miniDocument.body.appendChild(box);
  root = createRoot(box as unknown as Element);
  await show(A);
});
afterEach(() => {
  act(() => root.unmount());
  miniDocument.body.removeChild(box);
});

describe("three quick changes of the tab", () => {
  const orders = [[0, 1, 2], [0, 2, 1], [1, 0, 2], [1, 2, 0], [2, 0, 1], [2, 1, 0]];
  it.each(orders)("keeps each change, with the answers in the order %i %i %i", async (...order) => {
    for (const title of THREE) await press(toggle(title));
    expect(puts().map((p) => p.body.changed)).toEqual([
      ["draft_replies"], ["multi_rule_execution"], ["sensitive_data_protection"],
    ]);
    // The server writes in the order of the requests. The answers come back in another one.
    for (const put of puts()) put.commit();
    for (const i of order) await answer(puts()[i]);
    expect(THREE.map(on)).toEqual([true, true, true]);
    expect(text()).not.toContain("Saving…");
  });

  it("keeps the value of the newest save of one setting", async () => {
    await press(toggle(THREE[0]));
    await press(toggle(THREE[0]));
    for (const put of puts()) put.commit();
    await answer(puts()[1]);
    await answer(puts()[0]);
    expect(on(THREE[0])).toBe(false);
  });
});

describe("a failed save", () => {
  it("shows the server's value after a refusal, and keeps the other changes", async () => {
    for (const title of THREE) await press(toggle(title));
    await answer(puts()[0]);
    await fail(puts()[1], 403);
    await answer(puts()[2]);
    expect(THREE.map(on)).toEqual([true, false, true]);
    expect(text()).toContain("Refused by the server.");
    expect(text()).not.toContain(NOT_CONFIRMED);
  });

  it.each([undefined, 502])("says that it could not confirm a save with status %s", async (status) => {
    await press(toggle(THREE[0]));
    // The server wrote it, and the answer is lost.
    await fail(puts()[0], status, true);
    expect(text()).toContain(NOT_CONFIRMED);
    expect(on(THREE[0])).toBe(true);
  });

  it("says nothing on another mailbox", async () => {
    await press(toggle(THREE[0]));
    await show(B);
    await fail(puts()[0], 403);
    expect(text()).not.toContain("Refused by the server.");
    expect(on(THREE[0])).toBe(false);
    expect(text()).not.toContain("Saving…");
  });

  it("puts no answer of one mailbox on another", async () => {
    await press(toggle(THREE[0]));
    await show(B);
    await answer(puts()[0]);
    expect(on(THREE[0])).toBe(false);
  });
});

describe("the Insights switch", () => {
  const row = () => toggle("Insights");
  const error = () => miniDocument.querySelector("[data-insights-error]")?.textContent ?? null;

  it("does not hold the switch of another mailbox", async () => {
    await press(row());
    expect(row().disabled).toBe(true);
    await show(B);
    expect(row().disabled).toBe(false);
    await fail(puts()[0], 403);
    expect(error()).toBeNull();
  });

  it.each([
    [403, "Only a member who manages this mailbox can change this."],
    [409, "The change was not saved. Try again."],
    [500, NOT_CONFIRMED],
    [undefined, NOT_CONFIRMED],
  ])("says the reason for status %s", async (status, words) => {
    await press(row());
    await fail(puts()[0], status);
    expect(error()).toBe(words);
    expect(on("Insights")).toBe(false);
  });

  it("shows the server's value after a lost answer", async () => {
    await press(row());
    await fail(puts()[0], undefined, true);
    expect(on("Insights")).toBe(true);
  });

  it("clears the error at the next press, and after a change of mailbox", async () => {
    await press(row());
    await fail(puts()[0], 403);
    await press(row());
    expect(error()).toBeNull();
    await fail(puts()[1], 403);
    expect(error()).not.toBeNull();
    await show(B);
    expect(error()).toBeNull();
    await show(A);
    expect(error()).toBeNull();
  });
});

describe("the other saves of the tab", () => {
  it("the signature save names the signature only, and keeps a change made meanwhile", async () => {
    await press(card("Email signature").querySelector("button")!);
    await press(button("Save signature"));
    await press(toggle(THREE[0]));
    expect(puts().map((p) => p.body.changed)).toEqual([["signature"], ["draft_replies"]]);
    puts()[0].commit();
    await answer(puts()[1]);
    await answer(puts()[0]);
    expect(on(THREE[0])).toBe(true);
  });

  it("the digest dialog names what the member changed in it", async () => {
    await press(toggle("Digest"));
    await answer(puts()[0]);
    await press(card("Digest").querySelectorAll("button").find((b) => b.textContent.includes("Configure"))!);
    await settle();
    await press(button("Newsletter"));
    await press(button("Save"));
    expect(puts()[1].body.changed).toEqual(["digest_categories"]);
    // A change from elsewhere, which the dialog did not read.
    server.store[A].draft_replies = true;
    await answer(puts()[1]);
    expect(server.store[A]).toMatchObject({ draft_replies: true, digest_categories: ["Newsletter"] });
  });

  it("a dialog of the tab names what the member changed in it", async () => {
    await press(toggle("Follow-up reminders"));
    await answer(puts()[0]);
    await press(card("Follow-up reminders").querySelectorAll("button").find((b) => b.textContent.includes("Configure"))!);
    await press(all('input[type="checkbox"]')[0]);
    await press(button("Save"));
    expect(puts()[1].body.changed).toEqual(["follow_up_auto_draft"]);
    await answer(puts()[1]);
  });

  it.each([
    ["Writing style", "writing_style"],
    ["Personal instructions", "about"],
  ])("the %s dialog names its own text, and not a change made after it opened", async (title, name) => {
    await press(toggle(THREE[0]));
    await press(card(title).querySelector("button")!);
    await act(async () => { all("textarea")[0].enter("Short."); });
    await answer(puts()[0]);
    await press(button("Save"));
    expect(puts()[1].body.changed).toEqual([name]);
    await answer(puts()[1]);
    expect(on(THREE[0])).toBe(true);
    expect(server.store[A]).toMatchObject({ draft_replies: true, [name]: "Short." });
  });

  it("the Auto-run switch sends its marker and its name", async () => {
    await press(toggle("Run rules automatically on new mail"));
    expect(puts()[0].body).toMatchObject({ auto_run: true, auto_run_choice: true, changed: ["auto_run"] });
    await answer(puts()[0]);
    await press(toggle(THREE[0]));
    expect(puts()[1].body.auto_run_choice).toBeUndefined();
  });
});

describe("a form that stays open", () => {
  const openStyle = () => press(card("Writing style").querySelector("button")!);
  const generate = async () => {
    await press(all("button").find((b) => b.textContent.includes("Generate from my sent mail"))!);
    await settle();
  };
  const type = (words: string) => act(async () => { all("textarea")[0].enter(words); });

  it("saves the old text over a generated style", async () => {
    await openStyle();
    await generate();
    await type("");
    await press(button("Save"));
    expect(puts()[0].body.changed).toEqual(["writing_style"]);
    await answer(puts()[0]);
    expect(server.store[A].writing_style).toBe("");
  });

  it("shows a generated style on the card after a close with no save", async () => {
    await openStyle();
    await generate();
    await press(all("button").find((b) => b.textContent === "")!);
    expect(card("Writing style").textContent).toContain("Generated.");
  });

  it("names the style after a generate whose answer is lost", async () => {
    server.generateLost = true;
    await openStyle();
    await generate();
    await press(button("Save"));
    expect(puts()[0].body.changed).toEqual(["writing_style"]);
  });

  it("shows the server's style after a lost answer", async () => {
    server.generateLost = true;
    await openStyle();
    await generate();
    expect(card("Writing style").textContent).toContain("Generated.");
  });

  it.each([undefined, 502])("the digest dialog names again what it could not confirm (%s)", async (status) => {
    await press(toggle("Digest"));
    await answer(puts()[0]);
    await press(card("Digest").querySelectorAll("button").find((b) => b.textContent.includes("Configure"))!);
    await settle();
    await press(button("Newsletter"));
    await press(button("Save"));
    await fail(puts()[1], status, true);
    await press(button("Newsletter"));
    await press(button("Save"));
    expect(puts()[2].body.changed).toEqual(["digest_categories"]);
    await answer(puts()[2]);
    expect(server.store[A].digest_categories).toEqual([]);
  });

  it("the digest dialog does not name a refused change again", async () => {
    await press(toggle("Digest"));
    await answer(puts()[0]);
    await press(card("Digest").querySelectorAll("button").find((b) => b.textContent.includes("Configure"))!);
    await settle();
    await press(button("Newsletter"));
    await press(button("Save"));
    await fail(puts()[1], 403);
    await press(button("Newsletter"));
    await press(button("Save"));
    expect(puts()[2].body.changed).toEqual([]);
  });
});

describe("two saves where the older one still runs (task 7197)", () => {
  const commit = (i: number) => puts()[i].commit();
  const openDigest = async () => {
    await press(card("Digest").querySelectorAll("button").find((b) => b.textContent.includes("Configure"))!);
    await settle();
  };
  const frequency = (value: string) => act(async () => {
    const select = all("select").find((s) =>
      s.querySelectorAll("option").some((o) => o.textContent === "Weekly"))!;
    select.value = value;
    select.dispatchEvent(new MiniEvent("change"));
  });

  it("reads after the older save when the newer save of a setting is refused", async () => {
    await press(toggle(THREE[0]));
    await press(toggle(THREE[0]));
    await fail(puts()[1], 403);
    expect(text()).toContain("Refused by the server.");
    commit(0);
    await answer(puts()[0]);
    expect(server.store[A].draft_replies).toBe(true);
    expect(on(THREE[0])).toBe(true);
    expect(text()).not.toContain("Saving…");
  });

  it("keeps the value of the digest dialog over an older answer of the tab", async () => {
    await press(toggle("Digest"));
    commit(0);
    await openDigest();
    await frequency("OFF");
    await press(button("Save"));
    await answer(puts()[1]);
    await answer(puts()[0]);
    expect(server.store[A].digest_frequency).toBe("OFF");
    expect(on("Digest")).toBe(false);
  });

  it("reads after the older save when the save of the dialog is refused", async () => {
    await press(toggle("Digest"));
    await openDigest();
    await frequency("WEEKLY");
    await press(button("Save"));
    await fail(puts()[1], 403);
    await answer(puts()[0]);
    expect(server.store[A].digest_frequency).toBe("DAILY");
    expect(on("Digest")).toBe(true);
  });
});

describe("the saves outside the tab", () => {
  const sent: AssistantSettingsSave[] = [];
  const api = {
    getAssistantSettings: async () => stored(A),
    saveAssistantSettings: async (body: AssistantSettingsSave) => { sent.push(body); return body; },
  };

  it("each names what it changes", async () => {
    sent.length = 0;
    await setDraftReplies(api as never, A, true);
    await setAutoRun(api, A, true);
    expect(sent.map((b) => b.changed)).toEqual([["draft_replies"], ["auto_run"]]);
    const prior = { follow_up_awaiting_days: 0, follow_up_days: 0, follow_up_auto_draft: false };
    for (const body of [offerBody(stored(A)), undoBody(stored(A), prior)]) {
      expect(body.changed).toEqual(["follow_up_awaiting_days", "follow_up_auto_draft"]);
    }
  });
});

describe("the rules of an answer", () => {
  it("takes only the named settings and the fields that follow them", () => {
    const now = stored(A);
    const from = { ...stored(A), about: "new", writing_style: "new", auto_run: true, auto_run_chosen: true };
    expect(withSettings(now, from, ["auto_run"])).toEqual({ ...now, auto_run: true, auto_run_chosen: true });
    expect(withSettings(now, { ...from, account_id: B }, ["about"])).toBe(now);
  });

  it("names only what a form changed", () => {
    const opened = stored(A);
    expect(changedSettings(opened, { ...opened, org_domains: [] })).toEqual({});
    expect(changedSettings(opened, { ...opened, org_domains: ["x.test"] }))
      .toEqual({ org_domains: ["x.test"] });
  });

  it("names the settings that the gateway takes", () => {
    const gateway = readFileSync(new URL(
      "../../../../../../apps/services/gateway/gateway/routes/email/automation/assistant.py",
      import.meta.url,
    ), "utf8");
    const columns = /_SAVED_COLUMNS = \(([\s\S]*?)\n\)/.exec(gateway)![1];
    const names = [...columns.matchAll(/"(\w+)"/g)].map((m) => m[1]);
    expect([...SETTING_NAMES].sort()).toEqual([...names, "insights_enabled"].sort());
  });
});
