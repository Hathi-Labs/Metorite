/**
 * The rules of a chat upload (the incident of 2026-10-09).
 *
 * A member attached a .docx on My Tasks. The note told the agent to use a
 * `read_file` tool that does not exist. In the main chat the upload answered
 * 404, and the member saw only a red icon. These cases fence the one list of
 * kinds, the size cap, the error sentence and the note.
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import {
  CHAT_UPLOAD_ACCEPT,
  CHAT_UPLOAD_ACCEPT_ATTR,
  CHAT_UPLOAD_MAX_BYTES,
  postUpload,
  refuseUpload,
  uploadEach,
  uploadErrorMessage,
  uploadNote,
  parseUploadNote,
  wordsOfMessage,
} from "./chatUpload";

const REPO = join(process.cwd(), "..", "..");

function pyKinds(file: string, from: string, to: string): Set<string> {
  const src = readFileSync(join(REPO, file), "utf-8");
  const at = src.indexOf(from);
  expect(at, `${from} in ${file}`).toBeGreaterThan(-1);
  const end = src.indexOf(to, at);
  expect(end, `${to} after ${from}`).toBeGreaterThan(at);
  return new Set(Array.from(src.slice(at, end).matchAll(/"(\.[a-z0-9]+)"/g), (m) => m[1]));
}

const GATEWAY = () => pyKinds(
  "apps/services/gateway/gateway/routes/workspace.py", "_ALLOWED_EXTENSIONS = {", "}",
);

describe("the one list of kinds", () => {
  it("is the gateway's own list: the client refuses only what the gateway refuses", () => {
    const gateway = GATEWAY();
    expect(gateway.size).toBeGreaterThan(30);
    expect(new Set(CHAT_UPLOAD_ACCEPT)).toEqual(gateway);
    expect(CHAT_UPLOAD_ACCEPT).toHaveLength(gateway.size);
  });

  it("lets the gateway take every kind read_attachment reads", () => {
    // SUPPORTED_SUFFIXES is built from three sets in attachment_text.py.
    const readable = pyKinds(
      "packages/acb_skills/acb_skills/attachment_text.py",
      "_TEXT_SUFFIXES = ", "SUPPORTED_SENTENCE = ",
    );
    expect(readable.size).toBeGreaterThan(5);
    const gateway = GATEWAY();
    for (const kind of readable) expect(gateway.has(kind), kind).toBe(true);
  });

  it("is the input's accept attribute", () => {
    expect(CHAT_UPLOAD_ACCEPT_ATTR.split(",")).toEqual([...CHAT_UPLOAD_ACCEPT]);
  });

  it("caps a file at the gateway's number, 50 MB, and reads it on the server", () => {
    // Each cap in Python is a product of numbers. The three must be equal.
    const cap = (file: string, name: string): number => {
      const src = readFileSync(join(REPO, file), "utf-8");
      const m = src.match(new RegExp(`^${name} = ([0-9][0-9_ *]*[0-9])`, "m"));
      expect(m, `${name} in ${file}`).not.toBeNull();
      return m![1].split("*").reduce((a, n) => a * Number(n.trim().replace(/_/g, "")), 1);
    };
    expect(CHAT_UPLOAD_MAX_BYTES).toBe(50 * 1024 * 1024);
    expect(cap("apps/services/gateway/gateway/routes/workspace.py", "_MAX_UPLOAD_BYTES"))
      .toBe(CHAT_UPLOAD_MAX_BYTES);
    expect(cap("packages/acb_skills/acb_skills/attachment_text.py", "CHAT_MAX_FILE_BYTES"))
      .toBe(CHAT_UPLOAD_MAX_BYTES);
  });
});

describe("refuseUpload", () => {
  it("lets a readable file under the cap go", () => {
    expect(refuseUpload([{ name: "Brief.DOCX", size: 38_000 }])).toBeNull();
    expect(refuseUpload([{ name: "photo.png", size: 1 }])).toBeNull();
  });

  it("lets a file of 50 MB go", () => {
    expect(refuseUpload([{ name: "big.pdf", size: CHAT_UPLOAD_MAX_BYTES }])).toBeNull();
  });

  it("refuses a file over 50 MB before it is sent", () => {
    const why = refuseUpload([{ name: "big.pdf", size: CHAT_UPLOAD_MAX_BYTES + 1 }]);
    expect(why).toContain("big.pdf");
    expect(why).toContain("50 MB");
  });

  it("lets a kind go that the gateway takes and read_attachment cannot read", () => {
    for (const name of ["deck.pptx", "data.json", "tool.py", "bundle.zip", "c.yaml"]) {
      expect(refuseUpload([{ name, size: 10 }]), name).toBeNull();
    }
  });

  it("refuses a kind the gateway refuses (a drop skips accept)", () => {
    const why = refuseUpload([{ name: "setup.exe", size: 10 }]);
    expect(why).toContain("setup.exe");
    expect(why).toContain(".docx");
  });
});

describe("uploadErrorMessage", () => {
  const NO_WS = "No workspace found for this session. Start a chat with an agent first.";

  it("reads the gateway's detail through the proxy's wrapper", () => {
    const body = { error: JSON.stringify({ detail: NO_WS }) };
    expect(uploadErrorMessage(404, body)).toBe(NO_WS);
  });

  it("reads a bare detail too", () => {
    expect(uploadErrorMessage(400, { detail: "Unsupported file type: .exe." })).toBe(
      "Unsupported file type: .exe.",
    );
  });

  it("names the cap on a 413 with no detail", () => {
    expect(uploadErrorMessage(413, null)).toContain("50 MB");
  });

  it("never shows a server's raw body for a 5xx", () => {
    const msg = uploadErrorMessage(500, { error: "Traceback (most recent call last)…" });
    expect(msg).toBe("The upload failed (HTTP 500). Try again.");
  });
});

describe("uploadNote", () => {
  const note = uploadNote([{ name: "brief.docx", path: "inputs/t-1/brief.docx" }]);

  it("names read_attachment, the one reader, and never read_file", () => {
    expect(note).toContain("read_attachment");
    expect(note).not.toContain("read_file");
  });

  it("keeps the 📎 Uploaded lead and the path that read_attachment takes", () => {
    expect(note.startsWith("📎 Uploaded 1 file(s): brief.docx")).toBe(true);
    expect(note).toContain("`inputs/t-1/brief.docx`");
  });

  it("lists no kinds, so a new kind needs no edit here", () => {
    for (const kind of [".pdf", ".xlsx", ".txt", ".csv", ".html"]) {
      expect(note).not.toContain(kind);
    }
  });
});

describe("postUpload", () => {
  function server(...statuses: number[]) {
    const urls: string[] = [];
    const impl = (async (url: string) => {
      urls.push(url);
      return new Response("{}", { status: statuses.shift() ?? 200 });
    }) as unknown as typeof fetch;
    return { impl, urls };
  }

  it("retries one 404, when the session row may still be on its way", async () => {
    const { impl, urls } = server(404, 200);
    const res = await postUpload("s1", new FormData(), 0, impl);
    expect(res.status).toBe(200);
    expect(urls).toEqual(["/api/agent/workspace/s1/upload", "/api/agent/workspace/s1/upload"]);
  });

  it("retries a 404 only once, and nothing else", async () => {
    const twice = server(404, 404, 200);
    expect((await postUpload("s1", new FormData(), 0, twice.impl)).status).toBe(404);
    expect(twice.urls).toHaveLength(2);
    for (const status of [200, 400, 413, 500]) {
      const once = server(status, 200);
      expect((await postUpload("s1", new FormData(), 0, once.impl)).status).toBe(status);
      expect(once.urls).toHaveLength(1);
    }
  });
});

describe("uploadEach", () => {
  const files = [new File(["a"], "a.txt"), new File(["b"], "b.txt"), new File(["c"], "c.txt")];

  function server(...statuses: number[]) {
    const sent: string[][] = [];
    const impl = (async (_url: string, init: RequestInit) => {
      const form = init.body as FormData;
      const names = form.getAll("files").map((f) => (f as File).name);
      sent.push(names);
      const status = statuses.shift() ?? 200;
      return new Response(JSON.stringify(status === 200 ? [{ name: names[0] }] : {}), { status });
    }) as unknown as typeof fetch;
    return { impl, sent };
  }

  it("sends one file in each request, so no request passes the proxy limit", async () => {
    const { impl, sent } = server();
    const got = await uploadEach("s1", files, 0, impl);
    expect(sent).toEqual([["a.txt"], ["b.txt"], ["c.txt"]]);
    expect(got.failed).toBeNull();
    expect(got.uploaded).toHaveLength(3);
  });

  it("stops at a refusal and keeps the files before it", async () => {
    const { impl, sent } = server(200, 413);
    const got = await uploadEach("s1", files, 0, impl);
    expect(sent).toHaveLength(2);
    expect(got.failed?.status).toBe(413);
    expect(got.uploaded).toEqual([{ name: "a.txt" }]);
  });
});

describe("the default agent's aliases", () => {
  it("are the same on the gateway's upload route as in the chat proxy", async () => {
    const { DEFAULT_AGENT_NAMES } = await import("./chatMemorySave");
    const src = readFileSync(
      join(REPO, "apps/services/gateway/gateway/routes/workspace.py"), "utf-8",
    );
    const at = src.indexOf("_DEFAULT_CHAT_AGENT_ALIASES: frozenset[str] = frozenset({");
    expect(at).toBeGreaterThan(-1);
    const block = src.slice(at, src.indexOf("})", at));
    const py = new Set(Array.from(block.matchAll(/"([^"]*)"/g), (m) => m[1]));
    expect(py).toEqual(new Set(DEFAULT_AGENT_NAMES));
  });
});

describe("parseUploadNote (IMG-1)", () => {
  const one = [{ name: "my shot.png", path: "inputs/chat-1/my shot.png" }];
  const three = [
    { name: "a.png", path: "inputs/chat-1/a.png" },
    { name: "Q3 plan.pdf", path: "inputs/chat-1/Q3 plan.pdf" },
    { name: "notes.txt", path: "inputs/chat-1/notes.txt" },
  ];

  it("reads back what uploadNote wrote, for 1 and 3 files", () => {
    expect(parseUploadNote(uploadNote(one))).toEqual({ words: "", files: one });
    expect(parseUploadNote(uploadNote(three))).toEqual({ words: "", files: three });
  });

  it("returns the words that come before the note", () => {
    const text = `Add this task.\n\nUse the shot.\n\n${uploadNote(one)}`;
    expect(parseUploadNote(text)).toEqual({ words: "Add this task.\n\nUse the shot.", files: one });
  });

  it("reads the note that the WhatsApp bot writes (FILES-5a)", () => {
    // `test_wac_files.py` fails when the bot writes another text for this name:
    // Q3 `plan`<U+2028><U+202E>«final».pdf
    const turn =
      "Read it\n\n📎 Uploaded 1 file(s): Q3 _plan____final_.pdf\n\nPaths: `inputs/chat-1/Q3 _plan____final_.pdf`\n\nRead them with read_attachment.";
    expect(parseUploadNote(turn)).toEqual({
      words: "Read it",
      files: [{ name: "Q3 _plan____final_.pdf", path: "inputs/chat-1/Q3 _plan____final_.pdf" }],
    });
  });

  it("leaves a changed or partial note as text", () => {
    const note = uploadNote(three);
    expect(parseUploadNote(note.replace("3 file(s)", "2 file(s)"))).toBeNull();
    expect(parseUploadNote(note.replace("a.png,", "b.png,"))).toBeNull();
    expect(parseUploadNote(note.replace("Read them with read_attachment.", "Read them."))).toBeNull();
    expect(parseUploadNote(note.split("\n\n").slice(0, 2).join("\n\n"))).toBeNull();
    expect(parseUploadNote(`${note}\n\nMore words.`)).toBeNull();
    expect(parseUploadNote("Just words.")).toBeNull();
  });

  it("gives a preview and a copy that never show a half note", () => {
    expect(wordsOfMessage(`Hello\n\n${uploadNote(one)}`)).toBe("Hello");
    expect(wordsOfMessage(uploadNote(one))).toBe("📎 my shot.png");
    expect(wordsOfMessage(uploadNote(three))).toBe("📎 3 files");
    expect(wordsOfMessage("plain")).toBe("plain");
  });

  it("keeps the note byte for byte (the model contract)", () => {
    expect(uploadNote(one)).toBe(
      "📎 Uploaded 1 file(s): my shot.png\n\nPaths: `inputs/chat-1/my shot.png`\n\nRead them with read_attachment.",
    );
  });
});
