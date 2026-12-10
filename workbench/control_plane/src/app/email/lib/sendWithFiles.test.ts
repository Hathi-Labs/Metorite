// Task 4965: an IMAP mail with files waits for the server. A failure keeps the
// draft, the text, the Bcc and the file. A success drops the current draft and
// each stale one. No undo window holds it. All names are synthetic.
import { readFileSync } from "node:fs";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createAutosave, type SavedDraft } from "./draftAutosave";
import { useEmailStore } from "./emailStore";
import { SEND_UNCONFIRMED, sendWithFiles, settleSaves } from "./sendWithFiles";

const MAIL = {
  accountId: "imap-1",
  to: ["a@example.test"],
  bcc: ["hidden@example.test"],
  subject: "Quote",
  bodyText: "The quote is attached.",
  attachments: [{ filename: "quote.pdf", mimeType: "application/pdf", contentB64: "cXVvdGU=" }],
};

let posted: Record<string, unknown>[] = [];

function server(answer: () => Promise<Response>) {
  vi.stubGlobal("fetch", vi.fn(async (_url: string, init?: RequestInit) => {
    posted.push(JSON.parse(String(init?.body)));
    return answer();
  }));
}
const reply = (status: number, body: unknown) =>
  () => Promise.resolve(new Response(JSON.stringify(body), { status }));

/** A composer with one draft and one stale draft of another mailbox. */
function composer() {
  const state = {
    autosave: createAutosave(),
    session: 3,
    draftId: "draft-now" as string | null,
    last: { session: 3, from: "imap-1", id: "draft-now" } as SavedDraft | null,
    stale: ["draft-old-mailbox"],
    discarded: [] as string[],
  };
  const send = () => sendWithFiles(
    MAIL,
    {
      autosave: state.autosave,
      session: 3,
      live: () => ({ session: state.session, draftId: state.draftId }),
      last: () => state.last,
      stale: state.stale,
    },
    (id) => state.discarded.push(id),
  );
  return { state, send };
}

beforeEach(() => {
  posted = [];
  useEmailStore.setState({ error: null, pendingSend: null });
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("a send that fails", () => {
  it.each([
    ["the mail server refuses", reply(502, { detail: "The mail server did not send this mail." }),
      "The mail server did not send this mail."],
    ["the proxy wait ends", reply(502, { error: "TimeoutError" }),
      "Couldn't confirm the send (status 502). Check Sent before you send again"],
    ["no answer comes", () => Promise.reject(new TypeError("Failed to fetch")), SEND_UNCONFIRMED],
  ])("keeps each draft when %s", async (_name, answer, words) => {
    server(answer);
    const { state, send } = composer();
    await expect(send()).rejects.toThrow(words);
    expect(state.discarded).toEqual([]);
    expect(state.stale).toEqual(["draft-old-mailbox"]);
    expect(useEmailStore.getState().error).toBe(words);
    // One request, and no second draft save with the file.
    expect(posted).toHaveLength(1);
  });
});

describe("a send that works", () => {
  it("drops the current draft and each stale one, after the answer", async () => {
    let finish = () => {};
    server(() => new Promise((resolve) => {
      finish = () => resolve(new Response(JSON.stringify({ id: "m-1" }), { status: 200 }));
    }));
    const { state, send } = composer();
    const done = send();
    await Promise.resolve();
    expect(state.discarded).toEqual([]);
    finish();
    await done;
    expect(state.discarded).toEqual(["draft-now", "draft-old-mailbox"]);
  });

  it("drops its own draft when the member opened another reply during the send", async () => {
    const { state, send } = composer();
    server(async () => {
      state.session = 4;
      state.draftId = "draft-of-the-next-reply";
      state.last = { session: 4, from: "imap-1", id: "draft-of-the-next-reply" };
      return new Response(JSON.stringify({ id: "m-1" }), { status: 200 });
    });
    await send();
    expect(state.discarded).toEqual(["draft-now", "draft-old-mailbox"]);
  });

  it("leaves at once, with no undo window", async () => {
    vi.useFakeTimers();
    server(reply(200, { id: "m-1" }));
    await composer().send();
    expect(posted).toHaveLength(1);
    expect(posted[0].bcc).toEqual(["hidden@example.test"]);
    expect(posted[0].attachments).toHaveLength(1);
    expect(useEmailStore.getState().pendingSend).toBeNull();
  });
});

describe("the save that waits at the Send press", () => {
  it("runs before a direct send, also behind a save that runs", async () => {
    const autosave = createAutosave();
    const ran: string[] = [];
    let release = () => {};
    autosave.schedule(() => new Promise<void>((resolve) => {
      release = () => { ran.push("first"); resolve(); };
    }), 1000, 3);
    autosave.flush();
    autosave.schedule(() => ran.push("last edit"), 1000, 3);
    const settled = settleSaves(autosave);
    release();
    await settled;
    expect(ran).toEqual(["first", "last edit"]);
  });
});

// Vitest has no DOM here, so the wiring of each composer is a source fence.
describe("each composer", () => {
  const read = (name: string) =>
    readFileSync(new URL(`../components/${name}.tsx`, import.meta.url), "utf-8");
  /** The `if (direct)` branch of the send, up to the next branch. */
  const directBranch = (source: string) => {
    const from = source.search(/(?:if|else if) \(direct\) \{\s+(?:\/\/.*\s+)*(?:let|await sendWithFiles)/);
    expect(from).toBeGreaterThan(0);
    const rest = source.slice(from);
    return rest.slice(0, rest.search(/\n\s+\} else/));
  };

  it.each(["ComposePanel", "ConversationView", "EmailDetail"])(
    "%s sends files through sendWithFiles, with no undo window", (name) => {
      const branch = directBranch(read(name));
      expect(branch).toContain("await sendWithFiles(");
      expect(branch).not.toMatch(/\bsendEmail\(|\bonSend\(|resetReplySession|saveDraft\(/);
      // The pending save runs first, so a failure leaves the last text.
      expect(read(name)).toContain("if (direct) await settleSaves(autosave);");
    });

  it.each(["ConversationView", "EmailDetail"])("%s sends the Bcc", (name) => {
    expect(directBranch(read(name))).toMatch(/bcc: bcc/);
  });

  it("keeps the draft of the composer on the direct path", () => {
    for (const name of ["ComposePanel", "EmailDetail"]) {
      expect(read(name), name).toMatch(/!direct && removed === "replace"/);
    }
  });
});
