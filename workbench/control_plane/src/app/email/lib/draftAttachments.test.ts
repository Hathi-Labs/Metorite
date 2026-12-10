// Task 4965: a file of each kind goes out in the wire shape of the gateway, on
// the draft save and on the send. A failed call says words, never
// "[object Object]". All names are synthetic.
import { readFileSync } from "node:fs";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fileToSendAttachment, saveDraft, sendEmail } from "./api";
import { sendsFilesDirect } from "./draftAutosave";

const XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
const DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document";

/** `[name, File.type, the type on the wire]`. */
const KINDS: [string, string, string][] = [
  ["quote.pdf", "application/pdf", "application/pdf"],
  ["sheet.xlsx", XLSX, XLSX],
  ["letter.docx", DOCX, DOCX],
  ["photo.png", "image/png", "image/png"],
  ["bundle.zip", "application/zip", "application/zip"],
  ["rows.csv", "text/csv", "text/csv"],
  ["unknown-file", "", "application/octet-stream"],
  ["rapport été 見積 2026.pdf", "application/pdf", "application/pdf"],
];

/** Node has no `FileReader`. This one reads a File as the browser does. */
class NodeFileReader {
  result = "";
  error: unknown = null;
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;
  readAsDataURL(file: File) {
    void file.arrayBuffer().then((buf) => {
      this.result = buf.byteLength
        ? `data:${file.type || "application/octet-stream"};base64,${Buffer.from(buf).toString("base64")}`
        : "data:";
      this.onload?.();
    });
  }
}

let calls: { url: string; body: Record<string, unknown> }[] = [];

function answer(status: number, body: unknown) {
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ url, body: JSON.parse(String(init?.body ?? "{}")) });
    return new Response(JSON.stringify(body), { status });
  }));
}

beforeEach(() => {
  calls = [];
  vi.stubGlobal("FileReader", NodeFileReader);
});
afterEach(() => vi.unstubAllGlobals());

describe("a picked file goes out in the wire shape", () => {
  it.each(KINDS)("%s", async (name, type, wireType) => {
    const picked = await fileToSendAttachment(new File(["synthetic"], name, { type }));
    const wire = [{
      filename: name,
      mime_type: wireType,
      content_b64: Buffer.from("synthetic").toString("base64"),
    }];
    answer(200, { id: "d-1" });
    await saveDraft({ accountId: "a-1", attachments: [picked] });
    await sendEmail({ accountId: "a-1", to: [], subject: "", bodyText: "", attachments: [picked] });
    expect(calls.map((c) => c.url)).toEqual(["/api/email/drafts", "/api/email/send"]);
    expect(calls[0].body.attachments).toEqual(wire);
    expect(calls[1].body.attachments).toEqual(wire);
  });

  it("gives an empty file no bytes", async () => {
    const picked = await fileToSendAttachment(new File([], "empty.txt", { type: "text/plain" }));
    expect(picked.contentB64).toBe("");
  });
});

describe("a failed call says words", () => {
  const fail = async (call: () => Promise<unknown>) =>
    call().then(
      () => { throw new Error("the call did not fail"); },
      (e: Error & { status?: number; detail?: unknown }) => e,
    );
  const save = () => saveDraft({ accountId: "a-1" });

  it("reads the msg texts of a 422 list, and keeps the raw detail", async () => {
    const detail = [
      { loc: ["body", "attachments", 0, "content_b64"], msg: "Field required" },
      { loc: ["body", "to"], msg: "Input should be a valid list" },
    ];
    answer(422, { detail });
    const err = await fail(save);
    expect(err.message).toBe("Field required. Input should be a valid list");
    expect(err.status).toBe(422);
    expect(err.detail).toEqual(detail);
  });

  it.each([
    [412, { error: "precondition_failed", message: "This draft changed." }, "This draft changed."],
    [409, { error: "draft_locked" }, "Couldn't save the draft (status 409)"],
    [409, { reason: "html_unavailable" }, "Couldn't save the draft (status 409)"],
  ])("reads a %s object detail", async (status, detail, words) => {
    answer(status, { detail });
    const err = await fail(save);
    expect(err.message).toBe(words);
    expect(err.detail).toEqual(detail);
  });

  it("names a draft save, a send and each other call truly", async () => {
    answer(502, { error: "TimeoutError" });
    expect((await fail(save)).message).toBe("Couldn't save the draft (status 502)");
    const send = () => sendEmail({ accountId: "a-1", to: [], subject: "", bodyText: "" });
    expect((await fail(send)).message).toContain("Check Sent before you send again");
  });
});

describe("a mailbox whose draft holds no file", () => {
  it("sends the files direct for IMAP only", () => {
    expect(sendsFilesDirect("imap", 1)).toBe(true);
    expect(sendsFilesDirect("imap", 0)).toBe(false);
    expect(sendsFilesDirect("gmail", 1)).toBe(false);
    expect(sendsFilesDirect("microsoft", 1)).toBe(false);
  });

  it("is asked by each of the three composers", () => {
    for (const name of ["ComposePanel", "ConversationView", "EmailDetail"]) {
      const source = readFileSync(new URL(`../components/${name}.tsx`, import.meta.url), "utf-8");
      expect(source, name).toMatch(/sendsFilesDirect\(\s*(fromAccount\?\.)?provider/);
    }
  });
});
