// Task 7503: a send keeps the draft of its session. Each test runs the real
// component (`composerRunner.test.helper.ts`) and the real store against a false gateway.
// All names are synthetic.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ComposePanel } from "../components/ComposePanel";
import { DraftCard } from "../components/ConversationView";
import { EmailDetail } from "../components/EmailDetail";
import { mapEmail } from "./api";
import { mailServer, mount, stubBrowser, type Mounted, type StoredDraft } from "./composerRunner.test.helper";
import {
  DRAFT_MAY_HOLD_FILES, filesSaved, noteContinued, SEND_STOPPED_UNSEEN, STOP_READ_MS, type DraftHandOver,
} from "./draftAutosave";
import { useEmailStore } from "./emailStore";
import type { Email, EmailAccount } from "./types";

type Props = Record<string, unknown>;
type Call = (...args: unknown[]) => unknown;

const account = (id: string, provider: EmailAccount["provider"]) =>
  ({
    id, provider, emailAddress: `${id}@own.test`, label: "", displayLabel: id, unreadCount: 0,
  }) as unknown as EmailAccount;

const mailRow = (id: string, thread: string, from: string, box = "box-1") => ({
  id,
  provider_message_id: `p-${id}`,
  thread_id: thread,
  account_id: box,
  folder: "inbox",
  subject: `Subject ${id}`,
  from_address: { name: from, email: `${from}@example.test` },
  to_addresses: [{ email: `${box}@own.test` }],
  body_text: `Text of ${id}`,
  received_at: "2026-01-01T00:00:00Z",
  is_read: true,
});
const ONE = mailRow("m-1", "t-1", "anna");
const TWO = mailRow("m-2", "t-2", "bert");
const THREADS = { "t-1": [ONE], "t-2": [TWO] };
const one = mapEmail(ONE);
const two = mapEmail(TWO);

const stored = (id: string, thread: string | null, to: string, body: string, files: string[]): StoredDraft => ({
  id, account: "box-1", thread, to: [`${to}@example.test`], cc: [], subject: "Re: kept", body, files,
});

let server = mailServer();
let open: Mounted[] = [];

/** Let time go on, and let each answer and each draw that is due happen. */
const tick = async (ms = 0) => {
  await vi.advanceTimersByTimeAsync(ms);
  for (let i = 0; i < 12; i += 1) await vi.advanceTimersByTimeAsync(0);
};
const show = (component: unknown, props: Props) => {
  const m = mount(component, props);
  open.push(m);
  return m;
};
const press = (props: Props, name = "onClick") => (props[name] as Call)();
const change = (m: Mounted, test: (p: Props) => boolean, value: string) =>
  (m.one(test).onChange as Call)(value);
/** The label of a button, as a text child. */
const says = (word: string) => (p: Props) =>
  typeof p.onClick === "function" && [p.children].flat().some((c) => c === word);
const isText = (p: Props) => "rows" in p && typeof p.onChange === "function";
const write = (m: Mounted, text: string) => (m.one(isText).onChange as Call)({ target: { value: text } });
const isTo = (p: Props) => p.ariaLabel === "To recipients";
const isFrom = (p: Props) => "defaultValue" in p && "authErrors" in p && typeof p.onChange === "function";
const pick = (m: Mounted, path: string) =>
  (m.one((p) => typeof p.onPick === "function").onPick as Call)({ path, name: path });
/** Each text that the composer shows as an alert, and the banner of the page. */
const shown = (m: Mounted) => [
  ...m.all((p) => p.role === "alert" || String(p.className).includes("text-destructive")).map((p) => p.children),
  useEmailStore.getState().error,
].filter((t) => typeof t === "string");

const isFileInput = (p: Props) => p.type === "file";
const isPicker = (p: Props) => typeof p.onPick === "function";
/** One file of the computer, with a reader that answers at once. */
const aFile = () => {
  vi.stubGlobal("FileReader", class {
    result = "data:text/plain;base64,YQ==";
    onload: (() => void) | null = null;
    readAsDataURL() { this.onload?.(); }
  });
  return { name: "late.txt", type: "text/plain", size: 1 };
};
/** Add a file in each way: the attach button, a drop, a paste and AI files. */
const addEachWay = async (m: Mounted) => {
  const file = aFile();
  const data = { types: ["Files"], files: [file], items: [], getData: () => "" };
  const event = { dataTransfer: data, clipboardData: data, preventDefault: () => {} };
  (m.one(isFileInput).onChange as Call)({ target: { files: [file], value: "" } });
  (m.one((p) => typeof p.onDrop === "function").onDrop as Call)(event);
  (m.one(isText).onPaste as Call)(event);
  pick(m, "late.pdf");
  for (const chip of m.all((p) => "attachedPaths" in p)) {
    (chip.onPaste as Call)({ path: "late-ref.pdf", name: "late-ref.pdf" });
  }
  await tick();
};
/** If each file control is off. */
const filesOff = (m: Mounted) => [m.one(isFileInput), m.one(isPicker)].map((p) => Boolean(p.disabled));
const fileRows = (m: Mounted) => m.all((p) => p.title === "Remove attachment").length;
/** Press each Remove button, as it stands, and say if each one is off. */
const removeEach = async (m: Mounted) => {
  const rows = m.all((p) => p.title === "Remove attachment");
  const off = rows.map((p) => Boolean(p.disabled));
  for (const p of rows) press(p);
  await tick();
  return off;
};
/** The Remove buttons of two files, during a send that runs and after it fails. */
const removeInSend = async (m: Mounted, fail: () => void) => {
  expect(fileRows(m)).toBe(2);
  expect(await removeEach(m)).toEqual([true, true]);
  expect(fileRows(m)).toBe(2);
  server.refuseSend();
  fail();
  await tick();
  expect(shown(m)).toContain("The send failed");
  expect(fileRows(m)).toBe(2);
  expect((await removeEach(m))[0]).toBe(false);
  expect(fileRows(m)).toBeLessThan(2);
};
/** One file of the computer, and one of AI files. */
const addTwo = async (m: Mounted) => {
  (m.one(isFileInput).onChange as Call)({ target: { files: [aFile()], value: "" } });
  pick(m, "anna.pdf");
  await tick();
};
const chips = (m: Mounted) => m.all((p) => "attachedPaths" in p).length;
/** The file controls during a send that runs, and after it fails. */
const filesInSend = async (m: Mounted, fail: () => void) => {
  expect(filesOff(m)).toEqual([true, true]);
  expect(chips(m)).toBe(0);
  await addEachWay(m);
  expect(fileRows(m)).toBe(0);
  server.refuseSend();
  fail();
  await tick();
  expect(shown(m)).toContain("The send failed");
  expect(fileRows(m)).toBe(0);
  expect(filesOff(m)).toEqual([false, false]);
  expect(chips(m)).toBe(1);
  await addEachWay(m);
  expect(fileRows(m)).toBeGreaterThan(3);
};

/** The composer shows the words, one time, and the page shows no banner. */
const onlyHere = (m: Mounted, words: string) => {
  expect(shown(m)).toEqual([words]);
  expect(useEmailStore.getState().error).toBeNull();
};
/** The page shows the words, one time, and no composer does. */
const onlyOnPage = (m: Mounted, words: string) => {
  expect(shown(m)).toEqual([words]);
  expect(useEmailStore.getState().error).toBe(words);
};
/** Each request to `path` waits for the answer, and then it is refused. */
const refuseAt = (path: string, status: number, detail: string) => {
  const next = server.fetch;
  let answer = () => {};
  const gate = new Promise<void>((done) => { answer = done; });
  server.fetch = async (url, init) => {
    if (url !== path) return next(url, init);
    await gate;
    return new Response(JSON.stringify({ detail }), { status });
  };
  return answer;
};

beforeEach(() => {
  vi.useFakeTimers();
  server = mailServer(THREADS);
  vi.stubGlobal("fetch", (url: string, init?: RequestInit) => server.fetch(url, init));
  stubBrowser((name, value) => vi.stubGlobal(name, value));
  const quiet = async () => {};
  useEmailStore.setState({
    accounts: [account("box-1", "gmail"), account("box-2", "gmail"), account("box-3", "imap")],
    selectedAccountId: "box-1", authErrors: {}, emails: [], error: null, pendingSend: null,
    composeOpen: false, composeDraftId: null, composeDefaults: null, viewerCommand: null,
    triggerSync: quiet, softRefresh: quiet, fetchEmails: quiet, hydrateEmail: () => {},
  });
});
afterEach(() => {
  for (const m of open) m.unmount();
  open = [];
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

// ── The inline reply ─────────────────────────────────────────────────────

const isSend = (p: Props) => p.icon === "Send" && "loading" in p;
const isDiscard = (p: Props) => p.title === "Discard this draft";
const start = async (mode: "reply" | "forward") => {
  useEmailStore.getState().setViewerCommand(mode);
  await tick(100);
};
const pane = async (email: Email) => {
  const m = show(EmailDetail, { email });
  await tick();
  return m;
};
/** Longer than each wait of the autosave, also of a draft with a file. */
const SAVED = 11_000;
/** Reply to mail one, save it once, then press Send while the next save runs. */
const sendInSave = async (m: Mounted, before?: () => void, first = "First words") => {
  await start("reply");
  if (first) write(m, first);
  await tick(SAVED);
  before?.();
  await tick();
  const release = server.slowSaves();
  write(m, "Words for Anna");
  await tick(SAVED);
  // The save runs at the press.
  expect(m.all((p) => p.children === "Saving draft…")).toHaveLength(1);
  press(m.one(isSend));
  await tick();
  expect(server.delivered).toEqual([]);
  return release;
};
const toAnna = (files: string[] = []) => ({
  account: "box-1", to: ["anna@example.test"], body: "Words for Anna", files,
});
/** What went out: the account, the people, the new text and the files. */
const went = () =>
  server.delivered.map((d) => ({ account: d.account, to: d.to, body: d.body.split("\n\nOn ")[0], files: d.files }));

describe("the inline reply", () => {
  it("sends the reply when the member stays", async () => {
    const m = await pane(one);
    const release = await sendInSave(m);
    release();
    await tick();
    expect(went()).toEqual([toAnna()]);
    expect(server.drafts.size).toBe(0);
    expect(m.all(isSend)).toEqual([]);
  });

  it("sends the same mail after a reply with a draft and a file opens", async () => {
    server.drafts.set("d-bert", stored("d-bert", "t-2", "bert", "Words for Bert", ["bert.pdf"]));
    const m = await pane(one);
    const release = await sendInSave(m);
    m.update({ email: two });
    await tick();
    await start("reply");
    expect(m.one(isText).value).toBe("Words for Bert");
    release();
    await tick();
    expect(went()).toEqual([toAnna()]);
    // The open reply and its draft stay as they are.
    expect(m.one(isText).value).toBe("Words for Bert");
    expect([...server.drafts.values()]).toEqual([
      stored("d-bert", "t-2", "bert", "Words for Bert", ["bert.pdf"])]);
  });

  it("sends the picked files after a reply with a draft and a file opens", async () => {
    server.drafts.set("d-bert", stored("d-bert", "t-2", "bert", "Words for Bert", ["bert.pdf"]));
    const m = await pane(one);
    const release = await sendInSave(m, () => pick(m, "anna.pdf"));
    m.update({ email: two });
    await tick();
    await start("reply");
    release();
    await tick();
    expect(went()).toEqual([toAnna(["anna.pdf"])]);
    expect(server.drafts.get("d-bert")?.files).toEqual(["bert.pdf"]);
  });

  it("sends the stored files of its draft after another mail opens", async () => {
    server.drafts.set("d-anna", stored("d-anna", "t-1", "anna", "Kept words", ["anna.pdf"]));
    const m = await pane(one);
    const release = await sendInSave(m);
    m.update({ email: two });
    await tick();
    release();
    await tick(SAVED);
    expect(went()).toEqual([toAnna(["anna.pdf"])]);
    expect(server.drafts.size).toBe(0);
  });

  it("sends the draft of its first save after another reply opens", async () => {
    server.drafts.set("d-bert", stored("d-bert", "t-2", "bert", "Words for Bert", ["bert.pdf"]));
    const m = await pane(one);
    await start("reply");
    const release = server.slowSaves();
    write(m, "Words for Anna");
    await tick(SAVED);
    press(m.one(isSend));
    await tick();
    m.update({ email: two });
    await tick();
    await start("reply");
    release();
    await tick(SAVED);
    expect(went()).toEqual([toAnna()]);
    expect([...server.drafts.values()]).toEqual([
      stored("d-bert", "t-2", "bert", "Words for Bert", ["bert.pdf"])]);
  });

  it("starts a new draft for a second reply of the conversation", async () => {
    server.drafts.set("d-anna", stored("d-anna", "t-1", "anna", "Kept words", ["anna.pdf"]));
    const m = await pane(one);
    const release = await sendInSave(m);
    await start("reply");
    write(m, "A second answer");
    await tick(SAVED);
    release();
    await tick(SAVED);
    expect(went()).toEqual([toAnna(["anna.pdf"])]);
    expect([...server.drafts.values()].map((d) => d.body.split("\n\nOn ")[0])).toEqual(["A second answer"]);
  });

  it("sends nothing after a change of From, and says it", async () => {
    server.drafts.set("d-anna", stored("d-anna", "t-1", "anna", "Kept words", ["anna.pdf"]));
    const m = await pane(one);
    const release = await sendInSave(m);
    change(m, isFrom, "box-2");
    await tick();
    release();
    await tick();
    expect(went()).toEqual([]);
    expect(shown(m)).toContain("Nothing was sent.");
    // The reply stays open with its text, so the next press sends it.
    expect(m.one(isText).value).toBe("Words for Anna");
    // The reply continued a draft, so the next Send stops once (task 7413).
    press(m.one(isSend));
    await tick(STOP_READ_MS);
    expect(went()).toEqual([]);
    onlyHere(m, DRAFT_MAY_HOLD_FILES);
    expect(server.deleted).not.toContain("d-anna");
    press(m.one(isSend));
    await tick(1300);
    expect(went()).toEqual([{ ...toAnna(), account: "box-2" }]);
    expect(useEmailStore.getState().error).toBeNull();
  });

  it("sends nothing after a discard, and says it", async () => {
    const m = await pane(one);
    const release = await sendInSave(m);
    press(m.one(isDiscard));
    await tick();
    release();
    await tick(10_000);
    expect(went()).toEqual([]);
    expect(server.drafts.size).toBe(0);
    expect(shown(m)).toContain("Nothing was sent.");
  });

  it("shows a failed send on the page after another mail opens", async () => {
    const m = await pane(one);
    const release = await sendInSave(m);
    m.update({ email: two });
    await tick();
    server.drafts.clear();
    release();
    await tick();
    expect(went()).toEqual([]);
    expect(useEmailStore.getState().error).toBe("Draft not found");
  });

  it("sends the same forward after a reply with a draft opens", async () => {
    server.drafts.set("d-bert", stored("d-bert", "t-2", "bert", "Words for Bert", ["bert.pdf"]));
    const m = await pane(one);
    await start("forward");
    change(m, isTo, "carl@example.test");
    write(m, "First note");
    await tick(1300);
    const release = server.slowSaves();
    write(m, "Note for Carl");
    await tick(1300);
    press(m.one(isSend));
    await tick();
    m.update({ email: two });
    await tick();
    await start("reply");
    release();
    await tick();
    expect(went()).toEqual([
      { account: "box-1", to: ["carl@example.test"], body: "Note for Carl", files: [] }]);
    expect(server.drafts.get("d-bert")?.body).toBe("Words for Bert");
  });

  it("saves the text of the open reply, on an IMAP send with files", async () => {
    useEmailStore.setState({ accounts: [account("box-1", "imap")] });
    server.drafts.set("d-bert", stored("d-bert", "t-2", "bert", "Words for Bert", []));
    const m = await pane(one);
    const release = await sendInSave(m, () => pick(m, "anna.pdf"));
    m.update({ email: two });
    await tick();
    await start("reply");
    write(m, "More words for Bert");
    await tick();
    release();
    await tick(1300);
    expect(went()).toEqual([toAnna(["anna.pdf"])]);
    expect([...server.drafts.values()].map((d) => [d.id, d.body.split("\n\nOn ")[0]])).toEqual([
      ["d-bert", "More words for Bert"]]);
  });
});

/** The text of each stored draft, with no quote. */
const texts = () => [...server.drafts.values()].map((d) => d.body.split("\n\nOn ")[0]);
const isPopOut = (p: Props) => p["aria-label"] === "Pop out to full composer";

describe("the inline reply, while it sends", () => {
  /** The drafts that the thread shows as cards. */
  const cards = (m: Mounted) => m.all((p) => Array.isArray(p.messages))
    .flatMap((p) => p.messages as Email[])
    .filter((e) => e.folder === "drafts").map((e) => e.id);

  it("shows its draft as no card, and shows it again after a failure", async () => {
    server.drafts.set("d-anna", stored("d-anna", "t-1", "anna", "Kept words", []));
    const m = await pane(one);
    expect(cards(m)).toEqual(["d-anna"]);
    const release = await sendInSave(m);
    m.update({ email: two });
    await tick();
    m.update({ email: one });
    await tick(20_000);
    expect(cards(m)).toEqual([]);
    server.refuseSave();
    release();
    await tick();
    expect(went()).toEqual([]);
    expect(cards(m)).toEqual(["d-anna"]);
  });

  it("holds the draft of its first save too, and no reply continues it", async () => {
    const m = await pane(one);
    const first = await sendInSave(m, undefined, "");
    // The save of the first wait ends, and the save of the send runs.
    const second = server.slowSaves();
    first();
    await tick();
    expect([...server.drafts.keys()]).toEqual(["new-1"]);
    await start("reply");
    await tick(20_000);
    expect(m.one(isText).value).toBe("");
    expect(cards(m)).toEqual([]);
    second();
    await tick();
    expect(went()).toEqual([toAnna()]);
    expect(server.drafts.size).toBe(0);
  });

  it("turns Pop out off", async () => {
    const m = await pane(one);
    await start("reply");
    expect(m.one(isPopOut).disabled).toBe(false);
    write(m, "Words for Anna");
    const release = server.slowSaves();
    await tick(SAVED);
    press(m.one(isSend));
    await tick();
    expect(m.one(isPopOut).disabled).toBe(true);
    release();
    await tick();
  });

  it("shows a failed send on the page after the reply closes, and keeps the text", async () => {
    const m = await pane(one);
    const release = await sendInSave(m);
    press(m.one((p) => p["aria-label"] === "Close the draft"));
    await tick();
    server.refuseSave();
    release();
    await tick();
    expect(went()).toEqual([]);
    expect(useEmailStore.getState().error).toBe("The save failed");
    expect([...server.drafts.values()].map((d) => d.body.split("\n\nOn ")[0])).toEqual(["Words for Anna"]);
  });

  it.each([
    ["with no draft yet", "gmail", ""],
    ["with a draft", "gmail", "First words"],
    ["on IMAP with files", "imap", "First words"],
  ] as const)("counts a change of From after another mail opens, %s", async (_name, provider, first) => {
    useEmailStore.setState({ accounts: [account("box-1", provider), account("box-2", provider)] });
    const m = await pane(one);
    const release = await sendInSave(m, provider === "imap" ? () => pick(m, "anna.pdf") : undefined, first);
    change(m, isFrom, "box-2");
    m.update({ email: two });
    await tick();
    release();
    await tick(SAVED);
    expect(went()).toEqual([]);
    expect(useEmailStore.getState().error).toBe("Nothing was sent.");
    expect([...server.drafts.values()].map((d) => d.body.split("\n\nOn ")[0])).toEqual(["Words for Anna"]);
  });

  it("is read-only, and it sends the text of the press", async () => {
    const m = await pane(one);
    const first = await sendInSave(m);
    const fields = [m.one(isText), m.one(isTo)];
    const second = server.slowSaves();
    first();
    await tick();
    write(m, "Later words");
    await tick(SAVED);
    second();
    await tick();
    expect(went()).toEqual([toAnna()]);
    expect(fields.map((f) => f.readOnly)).toEqual([true, true]);
  });

  it("has its file controls off, and on again after a failure", async () => {
    const m = await pane(one);
    await filesInSend(m, await sendInSave(m));
  });

  it("has its Remove buttons off, and on again after a failure", async () => {
    const m = await pane(one);
    await start("reply");
    write(m, "Words for Anna");
    await addTwo(m);
    const release = server.slowSaves();
    press(m.one(isSend));
    await tick();
    await removeInSend(m, release);
  });

  it("leaves the drop and the paste of the next reply on", async () => {
    const m = await pane(one);
    const release = await sendInSave(m);
    m.update({ email: two });
    await tick();
    await start("reply");
    const file = aFile();
    const data = { types: ["Files"], files: [file], items: [], getData: () => "" };
    const event = { dataTransfer: data, clipboardData: data, preventDefault: () => {} };
    (m.one((p) => typeof p.onDrop === "function").onDrop as Call)(event);
    await tick();
    expect(fileRows(m)).toBe(1);
    (m.one(isText).onPaste as Call)(event);
    await tick();
    expect(fileRows(m)).toBe(2);
    release();
    await tick();
  });

  it("leaves the file controls of the next reply on", async () => {
    const m = await pane(one);
    const release = await sendInSave(m);
    m.update({ email: two });
    await tick();
    await start("reply");
    expect(filesOff(m)).toEqual([false, false]);
    pick(m, "bert.pdf");
    await tick();
    expect(fileRows(m)).toBe(1);
    release();
    await tick();
  });

  it("leaves the next reply open to edits and to Pop out", async () => {
    const m = await pane(one);
    const release = await sendInSave(m);
    m.update({ email: two });
    await tick();
    await start("reply");
    expect(m.one(isText).readOnly).toBe(false);
    expect(m.one(isPopOut).disabled).toBe(false);
    release();
    await tick();
  });

  it("counts a From that still loads at the press", async () => {
    useEmailStore.setState({ accounts: [account("box-1", "gmail"), account("box-9", "gmail")] });
    const m = await pane(one);
    await start("reply");
    write(m, "Words for Anna");
    await tick();
    const loaded = server.slowSettings();
    change(m, isFrom, "box-9");
    await tick();
    press(m.one(isSend));
    await tick(8000);
    expect(went()).toEqual([]);
    expect(shown(m)).toContain("Nothing was sent.");
    loaded();
    await tick();
    press(m.one(isSend));
    await tick(8000);
    expect(went()).toEqual([{ ...toAnna(), account: "box-9" }]);
  });

  it("sends from the new From after a change and a failed send", async () => {
    const m = await pane(one);
    const first = await sendInSave(m);
    const second = server.slowSaves();
    first();
    await tick();
    change(m, isFrom, "box-2");
    await tick();
    server.refuseSend();
    second();
    await tick();
    expect(shown(m)).toContain("The send failed");
    press(m.one(isSend));
    await tick();
    expect(went()).toEqual([{ ...toAnna(), account: "box-2" }]);
    expect(server.drafts.size).toBe(0);
  });

  it("keeps its draft after the first From is picked again", async () => {
    useEmailStore.setState({ accounts: [account("box-1", "gmail"), account("box-8", "gmail")] });
    const m = await pane(one);
    const first = await sendInSave(m);
    const second = server.slowSaves();
    first();
    await tick();
    const loaded = server.slowSettings();
    change(m, isFrom, "box-8");
    await tick();
    server.refuseSend();
    second();
    await tick();
    expect(shown(m)).toContain("The send failed");
    change(m, isFrom, "box-1");
    loaded();
    await tick();
    write(m, "Words for Anna, again");
    await tick(SAVED);
    expect(server.deleted).toEqual([]);
    expect([...server.drafts.keys()]).toEqual(["new-1"]);
    press(m.one(isSend));
    await tick();
    expect(went()).toEqual([{ ...toAnna(), body: "Words for Anna, again" }]);
  });

  it("keeps its draft while a picked From still loads", async () => {
    useEmailStore.setState({ accounts: [account("box-1", "gmail"), account("box-7", "gmail")] });
    const m = await pane(one);
    const first = await sendInSave(m);
    const second = server.slowSaves();
    first();
    await tick();
    const loaded = server.slowSettings();
    change(m, isFrom, "box-7");
    await tick();
    server.refuseSend();
    second();
    await tick();
    expect(shown(m)).toContain("The send failed");
    write(m, "Words for Anna, again");
    await tick(SAVED);
    expect(server.deleted).toEqual([]);
    expect([...server.drafts.keys()]).toEqual(["new-1"]);
    expect(texts()).toEqual(["Words for Anna, again"]);
    loaded();
    await tick();
  });

  it("keeps the file of its draft while a picked From still loads", async () => {
    useEmailStore.setState({ accounts: [account("box-1", "gmail"), account("box-6", "gmail")] });
    const m = await pane(one);
    await start("reply");
    write(m, "Words for Anna");
    pick(m, "anna.pdf");
    await tick();
    const release = server.slowSaves();
    press(m.one(isSend));
    await tick();
    const loaded = server.slowSettings();
    change(m, isFrom, "box-6");
    await tick();
    server.refuseSend();
    release();
    await tick();
    expect(shown(m)).toContain("The send failed");
    write(m, "Words for Anna, again");
    await tick();
    press(m.one((p) => p["aria-label"] === "Close the draft"));
    await tick(SAVED);
    loaded();
    await tick();
    expect([...server.drafts.values()].map((d) => d.files)).toEqual([["anna.pdf"]]);
    expect(texts()).toEqual(["Words for Anna, again"]);
  });

  it("saves no text after a discard", async () => {
    const m = await pane(one);
    await start("reply");
    write(m, "Words for Anna");
    pick(m, "anna.pdf");
    await tick();
    const release = server.slowSaves();
    server.refuseSave();
    press(m.one(isSend));
    await tick();
    press(m.one(isDiscard));
    await tick();
    release();
    await tick(SAVED);
    expect(went()).toEqual([]);
    expect(texts()).toEqual([]);
  });

  it("saves the text of now after a send that failed", async () => {
    const m = await pane(one);
    const first = await sendInSave(m);
    const second = server.slowSaves();
    first();
    await tick();
    write(m, "Later words");
    await tick();
    server.refuseSend();
    second();
    await tick(SAVED);
    expect(m.one(isText).value).toBe("Later words");
    expect(texts()).toEqual(["Later words"]);
  });

  it("keeps and saves the text after a send that failed", async () => {
    const m = await pane(one);
    await start("reply");
    write(m, "First words");
    await tick(SAVED);
    write(m, "Words for Anna");
    await tick();
    server.refuseSave();
    press(m.one(isSend));
    await tick();
    expect(shown(m)).toContain("The save failed");
    expect(m.one(isText).value).toBe("Words for Anna");
    expect(m.one(isText).readOnly).toBe(false);
    await tick(SAVED);
    expect([...server.drafts.values()].map((d) => d.body.split("\n\nOn ")[0])).toEqual(["Words for Anna"]);
  });
});

// ── The full composer ────────────────────────────────────────────────────

/** The full composer, wired to the store as `page.tsx` wires it. */
function Page() {
  const s = useEmailStore();
  const d = s.composeDefaults;
  return ComposePanel({
    open: s.composeOpen,
    onClose: s.closeCompose,
    accountId: "box-1",
    onSend: async (params) => s.sendEmail(params),
    defaultTo: d?.to,
    defaultSubject: d?.subject,
    replyToBody: d?.replyToBody,
    unsavedEdit: d?.unsavedEdit,
    handOver: d?.handOver,
  });
}
const compose = async (
  to: string, text: string, handOver?: { draftId: string; draftHasFile: boolean }, unsavedEdit = true,
) => {
  useEmailStore.getState().openCompose({
    to: `${to}@example.test`, subject: "New", replyToBody: text, unsavedEdit,
    handOver: handOver ? Promise.resolve(handOver) : undefined,
  });
  await tick();
};
const isNewSend = (p: Props) => says("Send")(p) || says("Sending…")(p);
const close = (m: Mounted) => press(m.one((p) => p["aria-label"] === "Close the draft"));
const newInSave = async (before?: (m: Mounted) => void, first = "First words") => {
  const m = show(Page, {});
  await compose("anna", first, undefined, Boolean(first));
  await tick(1300);
  before?.(m);
  await tick();
  const release = server.slowSaves();
  write(m, "Words for Anna");
  await tick(1300);
  press(m.one(isNewSend));
  await tick();
  expect(server.delivered).toEqual([]);
  return { m, release };
};

describe("the words of a reply or a forward that did not go", () => {
  const close = (m: Mounted) => press(m.one((p) => p["aria-label"] === "Close the draft"));
  const LEAVE: [string, (m: Mounted) => void][] = [
    ["it closes", close],
    ["another mail opens", (m) => m.update({ email: two })],
    ["the pane goes", (m) => m.unmount()],
  ];

  it("show in the reply on the screen only", async () => {
    const m = await pane(one);
    const first = await sendInSave(m);
    const second = server.slowSaves();
    first();
    await tick();
    server.refuseSend();
    second();
    await tick();
    onlyHere(m, "The send failed");
  });

  it("show in the reply on the screen only, after a stop", async () => {
    const m = await pane(one);
    const release = await sendInSave(m);
    change(m, isFrom, "box-2");
    await tick();
    release();
    await tick();
    onlyHere(m, "Nothing was sent.");
  });

  it("show in the reply on the screen only, on IMAP with files", async () => {
    useEmailStore.setState({ accounts: [account("box-1", "imap")] });
    const m = await pane(one);
    await start("reply");
    write(m, "Words for Anna");
    pick(m, "anna.pdf");
    await tick();
    const answer = refuseAt("/api/email/send", 502, "The server said no");
    press(m.one(isSend));
    await tick();
    answer();
    await tick();
    onlyHere(m, "The server said no");
  });

  it.each(LEAVE)("show on the page only, when %s during the send of a reply", async (_name, leave) => {
    const m = await pane(one);
    const first = await sendInSave(m);
    const second = server.slowSaves();
    first();
    await tick();
    leave(m);
    await tick();
    server.refuseSend();
    second();
    await tick();
    onlyOnPage(m, "The send failed");
  });

  const forward = async (status: number, detail: string) => {
    const m = await pane(one);
    await start("forward");
    change(m, isTo, "anna@example.test");
    await tick();
    const answer = refuseAt("/api/email/forward", status, detail);
    press(m.one(isSend));
    await tick();
    return { m, answer };
  };
  const TOO_BIG = "The files of this mail come to 30.0 MB, so nothing was sent.";

  it.each([[413, TOO_BIG], [502, ""]])("show in the forward on the screen only, on a %i", async (status, detail) => {
    const { m, answer } = await forward(status, detail);
    answer();
    await tick();
    const words = shown(m);
    expect(words).toHaveLength(1);
    onlyHere(m, String(words[0]));
  });

  it.each(LEAVE)("show on the page only, when %s during a forward", async (_name, leave) => {
    const { m, answer } = await forward(413, TOO_BIG);
    leave(m);
    await tick();
    answer();
    await tick();
    onlyOnPage(m, TOO_BIG);
  });
});

describe("the full composer", () => {
  it("sends the mail when the member stays", async () => {
    const { m, release } = await newInSave();
    release();
    await tick();
    expect(went()).toEqual([toAnna()]);
    expect(server.drafts.size).toBe(0);
    expect(m.all(isText)).toEqual([]);
  });

  it("sends the same mail after another mail opens, and that mail stays open", async () => {
    const { m, release } = await newInSave();
    close(m);
    await tick();
    await compose("bert", "Words for Bert");
    release();
    await tick(1300);
    expect(went()).toEqual([toAnna()]);
    expect(m.one(isText).value).toBe("Words for Bert");
    expect([...server.drafts.values()].map((d) => d.body)).toEqual(["Words for Bert"]);
  });

  it("sends the same mail after a draft with a file opens", async () => {
    server.drafts.set("d-bert", stored("d-bert", "t-2", "bert", "Words for Bert", ["bert.pdf"]));
    const { m, release } = await newInSave((c) => pick(c, "anna.pdf"));
    close(m);
    await tick();
    await compose("bert", "Words for Bert", { draftId: "d-bert", draftHasFile: true });
    release();
    await tick(20_000);
    expect(went()).toEqual([toAnna(["anna.pdf"])]);
    expect(m.one(isText).value).toBe("Words for Bert");
    expect([...server.drafts.values()].map((d) => [d.id, d.files])).toEqual([["d-bert", ["bert.pdf"]]]);
  });

  /** Send a pop-out before its hand-over comes, and open another mail. */
  const sendBeforeHandOver = async (handOver: DraftHandOver) => {
    let give: (value: DraftHandOver) => void = () => {};
    const coming = new Promise<DraftHandOver>((done) => { give = done; });
    const m = show(Page, {});
    useEmailStore.getState().openCompose({
      to: "anna@example.test", subject: "New", replyToBody: "Words for Anna", unsavedEdit: true, handOver: coming,
    });
    await tick();
    pick(m, "anna.pdf");
    await tick();
    press(m.one(isNewSend));
    await tick();
    close(m);
    await tick();
    await compose("bert", "Words for Bert");
    give(handOver);
    await tick(20_000);
    expect(m.one(isText).value).toBe("Words for Bert");
  };

  it("uses the record of its hand-over, also after another mail opens (task 7413)", async () => {
    server.drafts.set("d-pop", stored("d-pop", "t-1", "anna", "Kept words", ["anna.pdf"]));
    const ref = { path: "anna.pdf", name: "anna.pdf" };
    await sendBeforeHandOver({
      draftId: "d-pop", draftHasFile: true,
      files: filesSaved(null, { id: "d-pop", session: 7 }, [], [ref], false, "box-1")!,
    });
    expect(went()).toEqual([toAnna(["anna.pdf"])]);
  });

  it("stops once for a continued draft of the reply, also after another mail opens (task 7413)", async () => {
    server.drafts.set("d-left", stored("d-left", "t-1", "anna", "Kept words", ["old.pdf"]));
    noteContinued("d-left");
    await sendBeforeHandOver({ left: ["d-left"] });
    expect(went()).toEqual([]);
    expect(useEmailStore.getState().error).toBe(SEND_STOPPED_UNSEEN);
    expect(server.deleted).not.toContain("d-left");
    expect(texts()).toContain("Words for Anna");
  });

  it("keeps the draft of the open mail, on an IMAP send with files", async () => {
    useEmailStore.setState({ accounts: [account("box-1", "imap")] });
    server.drafts.set("d-bert", stored("d-bert", "t-2", "bert", "Words for Bert", []));
    const { m, release } = await newInSave((c) => pick(c, "anna.pdf"));
    close(m);
    await tick();
    await compose("bert", "Words for Bert", { draftId: "d-bert", draftHasFile: false });
    release();
    await tick(1300);
    expect(went()).toEqual([toAnna(["anna.pdf"])]);
    expect(server.deleted).not.toContain("d-bert");
    expect(m.one(isText).value).toBe("Words for Bert");
    expect([...server.drafts.keys()]).toEqual(["d-bert"]);
  });

  it("sends nothing after a change of From, and says it", async () => {
    const { m, release } = await newInSave();
    change(m, isFrom, "box-2");
    await tick();
    release();
    await tick();
    expect(went()).toEqual([]);
    expect(shown(m)).toContain("Nothing was sent.");
    press(m.one(isNewSend));
    await tick(1300);
    expect(went()).toEqual([{ ...toAnna(), account: "box-2" }]);
    expect(useEmailStore.getState().error).toBeNull();
  });

  it("shows a failed send on the page after the window closes, and keeps the text", async () => {
    const { m, release } = await newInSave();
    close(m);
    await tick();
    server.refuseSave();
    release();
    await tick();
    expect(went()).toEqual([]);
    expect(useEmailStore.getState().error).toBe("The save failed");
    expect([...server.drafts.values()].map((d) => d.body)).toEqual(["Words for Anna"]);
  });

  it.each([
    ["with no draft yet", "gmail", ""],
    ["with a draft", "gmail", "First words"],
    ["on IMAP with files", "imap", "First words"],
  ] as const)("counts a change of From after another mail opens, %s", async (_name, provider, first) => {
    useEmailStore.setState({ accounts: [account("box-1", provider), account("box-2", provider)] });
    const { m, release } = await newInSave(provider === "imap" ? (c) => pick(c, "anna.pdf") : undefined, first);
    change(m, isFrom, "box-2");
    close(m);
    await tick();
    await compose("bert", "Words for Bert");
    release();
    await tick(1300);
    expect(went()).toEqual([]);
    expect(useEmailStore.getState().error).toBe("Nothing was sent.");
    expect([...server.drafts.values()].map((d) => d.body).sort()).toEqual(["Words for Anna", "Words for Bert"]);
  });

  it("is read-only while it sends, and sends the text of the press", async () => {
    const { m, release } = await newInSave();
    const fields = [m.one(isText), m.one(isTo)];
    const second = server.slowSaves();
    release();
    await tick();
    write(m, "Later words");
    await tick(1300);
    second();
    await tick();
    expect(went()).toEqual([toAnna()]);
    expect(fields.map((f) => f.readOnly)).toEqual([true, true]);
  });

  it("keeps and saves the text after a send that failed", async () => {
    const m = show(Page, {});
    await compose("anna", "First words");
    await tick(1300);
    write(m, "Words for Anna");
    await tick();
    server.refuseSave();
    press(m.one(isNewSend));
    await tick();
    expect(shown(m)).toContain("The save failed");
    expect(m.one(isText).value).toBe("Words for Anna");
    await tick(1300);
    expect([...server.drafts.values()].map((d) => d.body)).toEqual(["Words for Anna"]);
  });
});

describe("the words of a new mail that did not go", () => {
  it.each(["a refused send", "a stop"])("show in the window on the screen only, after %s", async (how) => {
    const { m, release } = await newInSave();
    const second = server.slowSaves();
    if (how === "a stop") change(m, isFrom, "box-2");
    else server.refuseSend();
    await tick();
    release();
    await tick();
    second();
    await tick();
    onlyHere(m, how === "a stop" ? "Nothing was sent." : "The send failed");
  });

  it("show on the page only, when the window closes", async () => {
    const { m, release } = await newInSave();
    close(m);
    await tick();
    server.refuseSend();
    release();
    await tick();
    onlyOnPage(m, "The send failed");
  });
});

describe("the file controls of the full composer", () => {
  it("are off while it sends, and on again after a failure", async () => {
    const { m, release } = await newInSave();
    await filesInSend(m, release);
  });

  it("have the Remove buttons off too", async () => {
    const m = show(Page, {});
    await compose("anna", "Words for Anna");
    await addTwo(m);
    const release = server.slowSaves();
    press(m.one(isNewSend));
    await tick();
    await removeInSend(m, release);
  });
});

describe("the full composer, after a send that failed", () => {
  const failed = async (act: (m: Mounted) => void) => {
    const { m, release } = await newInSave();
    const second = server.slowSaves();
    release();
    await tick();
    act(m);
    await tick();
    server.refuseSend();
    second();
    await tick();
    expect(shown(m)).toContain("The send failed");
    return m;
  };

  it("sends from the new From after a change", async () => {
    const m = await failed((c) => change(c, isFrom, "box-2"));
    press(m.one(isNewSend));
    await tick();
    expect(went()).toEqual([{ ...toAnna(), account: "box-2" }]);
    expect(server.drafts.size).toBe(0);
  });

  it("saves the text of now", async () => {
    const m = await failed((c) => write(c, "Later words"));
    await tick(1300);
    expect(m.one(isText).value).toBe("Later words");
    expect(texts()).toEqual(["Later words"]);
  });
});

// ── The draft card ───────────────────────────────────────────────────────

describe("the draft card", () => {
  it("sends its draft after another card shows", async () => {
    const drafts = [
      stored("d-anna", "t-1", "anna", "First words", ["anna.pdf"]),
      stored("d-bert", "t-2", "bert", "Words for Bert", ["bert.pdf"]),
    ];
    for (const d of drafts) server.drafts.set(d.id, d);
    const email = (d: StoredDraft) => mapEmail({
      ...ONE, id: d.id, thread_id: d.thread, folder: "drafts", to_addresses: d.to.map((e) => ({ email: e })),
      body_text: d.body, body_html: "", has_attachments: true,
    });
    const card = show(DraftCard, { draft: email(drafts[0]) });
    await tick();
    const release = server.slowSaves();
    write(card, "Words for Anna");
    await tick(11_000);
    press(card.one(says("Send")));
    await tick();
    expect(server.delivered).toEqual([]);
    card.unmount();
    const other = show(DraftCard, { draft: email(drafts[1]) });
    await tick();
    release();
    await tick();
    expect(went()).toEqual([toAnna(["anna.pdf"])]);
    expect(other.one(isText).value).toBe("Words for Bert");
    expect(server.drafts.get("d-bert")).toEqual(drafts[1]);
  });

  const draftMail = (d: StoredDraft) => mapEmail({
    ...ONE, id: d.id, folder: "drafts", to_addresses: d.to.map((e) => ({ email: e })), body_text: d.body, body_html: "",
  });

  it("is read-only while it sends, and sends the text of the press", async () => {
    const d = stored("d-anna", "t-1", "anna", "First words", []);
    server.drafts.set(d.id, d);
    const card = show(DraftCard, { draft: draftMail(d) });
    await tick();
    write(card, "Words for Anna");
    await tick();
    const release = server.slowSaves();
    press(card.one(says("Send")));
    await tick();
    const fields = [card.one(isText), card.one(isTo)];
    write(card, "Later words");
    await tick(SAVED);
    release();
    await tick();
    expect(went()).toEqual([toAnna()]);
    expect(fields.map((f) => f.readOnly)).toEqual([true, true]);
  });

  it("keeps and saves the text after a send that failed", async () => {
    const d = stored("d-anna", "t-1", "anna", "First words", []);
    server.drafts.set(d.id, d);
    const card = show(DraftCard, { draft: draftMail(d) });
    await tick();
    write(card, "Words for Anna");
    await tick();
    server.refuseSave();
    press(card.one(says("Send")));
    await tick();
    expect(shown(card)).toContain("The save failed");
    await tick(SAVED);
    expect(server.drafts.get("d-anna")?.body).toBe("Words for Anna");
  });

  const isCard = (p: Props) => (p.draft as Email | undefined)?.id === "d-anna";

  it("has its file controls off while it sends, and on again after a failure", async () => {
    const d = stored("d-anna", "t-1", "anna", "First words", []);
    server.drafts.set(d.id, d);
    const card = show(DraftCard, { draft: draftMail(d) });
    await tick();
    write(card, "Words for Anna");
    await tick();
    const release = server.slowSaves();
    press(card.one(says("Send")));
    await tick();
    await filesInSend(card, release);
  });

  it("has its Remove buttons off while it sends, and on again after a failure", async () => {
    const d = stored("d-anna", "t-1", "anna", "First words", []);
    server.drafts.set(d.id, d);
    const card = show(DraftCard, { draft: draftMail(d) });
    await tick();
    await addTwo(card);
    const release = server.slowSaves();
    press(card.one(says("Send")));
    await tick();
    await removeInSend(card, release);
  });

  it("holds its draft, and no reply continues it", async () => {
    const d = stored("d-anna", "t-1", "anna", "First words", []);
    server.drafts.set(d.id, d);
    const m = await pane(one);
    const card = show(DraftCard, { draft: draftMail(d) });
    await tick();
    const release = server.slowSaves();
    press(card.one(says("Send")));
    await tick();
    await start("reply");
    expect(m.one(isText).value).toBe("");
    // The card that sends stays in the thread.
    const thread = m.all((p) => Array.isArray(p.messages)).flatMap((p) => p.messages as Email[]);
    expect(thread.map((e) => e.id)).toContain("d-anna");
    release();
    await tick();
    expect(went()).toEqual([{ ...toAnna(), body: "First words" }]);
  });

  it("does not show for an opened draft that a reply sends", async () => {
    const d = stored("d-anna", "t-1", "anna", "Kept words", []);
    server.drafts.set(d.id, d);
    const m = await pane(one);
    const release = await sendInSave(m);
    m.update({ email: draftMail(d) });
    await tick();
    expect(m.all(isCard)).toEqual([]);
    server.refuseSave();
    release();
    await tick();
    expect(server.drafts.has("d-anna")).toBe(true);
  });

  it("ends the banner of the send before", async () => {
    const m = await pane(one);
    const release = await sendInSave(m);
    press(m.one(isDiscard));
    release();
    await tick();
    expect(useEmailStore.getState().error).toBe("Nothing was sent.");
    const d = stored("d-bert", "t-2", "bert", "Words for Bert", []);
    server.drafts.set(d.id, d);
    const card = show(DraftCard, { draft: draftMail(d) });
    await tick();
    press(card.one(says("Send")));
    await tick();
    expect(went().map((w) => w.body)).toEqual(["Words for Bert"]);
    expect(useEmailStore.getState().error).toBeNull();
  });

  it("saves the text of now after a send that failed", async () => {
    const d = stored("d-anna", "t-1", "anna", "First words", []);
    server.drafts.set(d.id, d);
    const card = show(DraftCard, { draft: draftMail(d) });
    await tick();
    write(card, "Words for Anna");
    await tick();
    const release = server.slowSaves();
    press(card.one(says("Send")));
    await tick();
    write(card, "Later words");
    await tick();
    server.refuseSend();
    release();
    await tick(SAVED);
    expect(texts()).toEqual(["Later words"]);
  });
});
