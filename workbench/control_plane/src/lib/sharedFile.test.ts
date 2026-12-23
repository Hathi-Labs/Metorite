/**
 * The file of the Android share sheet (TC-L7, `team_chats.md` §7.14). The real
 * worker `public/share-worker.js` runs here with the module that reads its file.
 */
import fs from "node:fs";
import path from "node:path";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { GET, POST } from "@/app/team-chats/share/route";

import { clearOutbox } from "./chatOutbox";
import {
  KEEP_MS,
  SHARE_PATH,
  SHARE_WORKER_URL,
  dropSharedFile,
  readyForShare,
  sharedName,
  takeSharedFile,
} from "./sharedFile";

const ORIGIN = "https://app.metorite.test";

/** The Cache Storage of a browser, small. */
function fakeCaches() {
  const stores = new Map<string, Map<string, Response>>();
  return {
    stores,
    open: async (name: string) => {
      const store = stores.get(name) ?? new Map<string, Response>();
      stores.set(name, store);
      return {
        put: async (key: string, res: Response) => void store.set(key, res),
        match: async (key: string) => store.get(key)?.clone(),
        delete: async (key: string) => store.delete(key),
      };
    },
    delete: async (name: string) => stores.delete(name),
  };
}

let browser: ReturnType<typeof fakeCaches>;
beforeEach(() => {
  browser = fakeCaches();
  vi.stubGlobal("caches", browser);
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

type Handler = (event: { request: Request; respondWith: (r: Promise<Response>) => void }) => void;

function worker(): Record<string, Handler> {
  const listeners: Record<string, Handler> = {};
  const scope = {
    location: { origin: ORIGIN },
    caches: browser,
    skipWaiting: () => undefined,
    addEventListener: (type: string, fn: Handler) => void (listeners[type] = fn),
  };
  const source = fs.readFileSync(path.join(process.cwd(), "public", "share-worker.js"), "utf8");
  new Function("self", source)(scope);
  return listeners;
}

/** What the worker answers, or null when it leaves the request to the server. */
async function ask(request: Request): Promise<Response | null> {
  let answer: Promise<Response> | null = null;
  worker().fetch({ request, respondWith: (r) => void (answer = r) });
  return answer;
}

const CHAT = "09/12/26, 10:01 - Arun: 40 cartons went out";
function share(...files: File[]): Request {
  const form = new FormData();
  for (const file of files) form.append("file", file);
  return new Request(`${ORIGIN}${SHARE_PATH}`, { method: "POST", body: form });
}
const txt = (name = "WhatsApp Chat with Dispatch.txt", type = "text/plain") => new File([CHAT], name, { type });

describe("a share, from the worker to the page", () => {
  it("opens Team chats, and the page gets the file with its name and its words", async () => {
    const res = await ask(share(txt("WhatsApp Chat with डिस्पैच 🚚.txt")));
    expect(res?.status).toBe(303);
    expect(res?.headers.get("location")).toBe(`${ORIGIN}/team-chats?shared=file`);
    const file = await takeSharedFile();
    expect(file?.name).toBe("WhatsApp Chat with डिस्पैच 🚚.txt");
    expect(await file?.text()).toBe(CHAT);
  });

  it("gives the file once", async () => {
    await ask(share(txt()));
    expect(await takeSharedFile()).not.toBeNull();
    expect(await takeSharedFile()).toBeNull();
  });

  it("takes the chat, and not a picture before it", async () => {
    await ask(share(new File(["x"], "IMG-1.jpg", { type: "image/jpeg" }), txt()));
    expect((await takeSharedFile())?.name).toBe("WhatsApp Chat with Dispatch.txt");
  });

  it("keeps the newest share only", async () => {
    await ask(share(txt("one.txt")));
    await ask(share(txt("two.txt")));
    expect((await takeSharedFile())?.name).toBe("two.txt");
    expect(await takeSharedFile()).toBeNull();
  });

  it("says that nothing arrived, with no file and with a broken storage", async () => {
    expect((await ask(share()))?.headers.get("location")).toBe(`${ORIGIN}/team-chats?shared=lost`);
    browser.open = async () => {
      throw new Error("QuotaExceededError");
    };
    expect((await ask(share(txt())))?.headers.get("location")).toBe(`${ORIGIN}/team-chats?shared=lost`);
    expect(await takeSharedFile()).toBeNull();
  });

  it("gives no file that waited too long, and deletes it", async () => {
    await ask(share(txt()));
    expect(await takeSharedFile(Date.now() + KEEP_MS + 1000)).toBeNull();
    expect(await takeSharedFile()).toBeNull();
  });

  it("leaves each other request to the server", async () => {
    expect(await ask(new Request(`${ORIGIN}${SHARE_PATH}`))).toBeNull();
    expect(await ask(new Request(`${ORIGIN}/team-chats/share/x`, { method: "POST", body: "x" }))).toBeNull();
    expect(await ask(new Request(`${ORIGIN}/api/team-chats`, { method: "POST", body: "x" }))).toBeNull();
  });
});

describe("a file with no ending", () => {
  it("gets the ending of its type, and an unknown type gets none", () => {
    expect(sharedName("WhatsApp Chat with Dispatch", "text/plain; charset=utf-8")).toBe("WhatsApp Chat with Dispatch.txt");
    expect(sharedName("", "application/zip")).toBe("chat.zip");
    expect(sharedName("a.zip", "text/plain")).toBe("a.zip");
    expect(sharedName("photo", "image/jpeg")).toBe("photo");
  });
});

describe("a member who leaves this browser", () => {
  it("leaves no shared file, at each place that clears the outbox", async () => {
    await ask(share(txt()));
    clearOutbox();
    expect(await takeSharedFile()).toBeNull();
  });
  it("can leave a browser with no storage", () => {
    vi.stubGlobal("caches", undefined);
    expect(() => dropSharedFile()).not.toThrow();
  });
});

describe("the worker of the share sheet", () => {
  const register = vi.fn(async (...given: [string, { scope: string }]) => void given);
  const unregister = vi.fn(async () => true);
  let found: { scope: string; unregister: () => Promise<boolean> } | undefined;
  beforeEach(() => {
    register.mockClear();
    unregister.mockClear();
    found = undefined;
    vi.stubGlobal("navigator", { serviceWorker: { register, getRegistration: async () => found } });
  });
  it("does not register while the flag is off, and takes itself off a phone that has it", async () => {
    vi.stubEnv("NEXT_PUBLIC_TEAM_CHATS_SHARE", "");
    await readyForShare();
    expect(unregister).not.toHaveBeenCalled();
    found = { scope: `${ORIGIN}${SHARE_PATH}`, unregister };
    await readyForShare();
    expect(unregister).toHaveBeenCalledTimes(1);
    expect(register).not.toHaveBeenCalled();
  });
  it("never takes off the worker of push", async () => {
    vi.stubEnv("NEXT_PUBLIC_TEAM_CHATS_SHARE", "");
    found = { scope: `${ORIGIN}/`, unregister };
    await readyForShare();
    expect(unregister).not.toHaveBeenCalled();
  });
  it("registers for its own path only, so no other request starts it", async () => {
    vi.stubEnv("NEXT_PUBLIC_TEAM_CHATS_SHARE", "1");
    await readyForShare();
    expect(register.mock.calls).toEqual([[SHARE_WORKER_URL, { scope: SHARE_PATH }]]);
  });
});

describe("a phone with no worker yet", () => {
  it("opens Team chats, which asks for the share again", () => {
    const res = POST();
    expect(res.status).toBe(303);
    expect(res.headers.get("location")).toBe("/team-chats?shared=lost");
    expect(GET().headers.get("location")).toBe("/team-chats");
  });
});

it("the worker listens to nothing but its share: no push and no notification", () => {
  expect(Object.keys(worker()).sort()).toEqual(["fetch", "install"]);
});
