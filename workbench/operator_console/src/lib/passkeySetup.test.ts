import { afterEach, describe, expect, it, vi } from "vitest";

import { setUpPasskey } from "./passkeySetup";

const OPTIONS = "/api/operator/signin/passkey/register/options";
const VERIFY = "/api/operator/signin/passkey/register/verify";
let asked: string[] = [];
const create = vi.fn();

function run(name: unknown, verify: Response = Response.json({ ok: true })) {
  asked = [];
  create.mockReset().mockResolvedValue({ id: "c", rawId: new ArrayBuffer(1), type: "public-key", response: { clientDataJSON: new ArrayBuffer(1), attestationObject: new ArrayBuffer(1) } });
  vi.stubGlobal("navigator", { credentials: { create } });
  vi.stubGlobal("fetch", async (url: string) => {
    asked.push(url);
    return url === VERIFY ? verify : Response.json({ options: { challenge: "AQ", rp: { name: "n" }, user: { id: "AQ", name, displayName: "x" }, pubKeyCredParams: [] } });
  });
}
afterEach(() => vi.unstubAllGlobals());

describe("the set-up of a passkey", () => {
  it("makes one for the person on the page, with no regard to case", async () => {
    run("a@example.com");
    expect(await setUpPasskey(" A@Example.com ")).toEqual({ next: "/" });
    expect(asked).toEqual([OPTIONS, VERIFY]);
  });

  it("🔴 the ticket of another person in this browser makes no passkey, and the page loads again", async () => {
    for (const [shown, name] of [["a@example.com", "b@example.com"], ["a@example.com", undefined], ["", ""], ["", "b@example.com"]]) {
      run(name);
      expect(await setUpPasskey(shown as string)).toEqual({ next: "/login" });
      expect(create).not.toHaveBeenCalled();
      expect(asked).toEqual([OPTIONS]);
    }
  });

  it("a prompt that the person closed, and a refusal, keep the page", async () => {
    run("a@example.com");
    create.mockRejectedValue(Object.assign(new Error("x"), { name: "NotAllowedError" }));
    expect(await setUpPasskey("a@example.com")).toEqual({ error: "No passkey was made. Try again.", again: false });
    expect(asked).toEqual([OPTIONS]);
    run("a@example.com", Response.json({ kind: "again", error: "E" }, { status: 401 }));
    expect(await setUpPasskey("a@example.com")).toMatchObject({ error: "E", again: true });
  });
});
