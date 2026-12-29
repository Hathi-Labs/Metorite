import { describe, expect, it, vi } from "vitest";

import { type CreateJson, hasPasskeys, makePasskey, promptWords, toBytes, toText, usePasskey } from "./webauthn";

const bytes = (...n: number[]) => new Uint8Array(n).buffer;

describe("the bytes of a passkey", () => {
  it("🔴 base64url with no padding, both ways, for each length", () => {
    for (let n = 0; n < 70; n += 1) {
      const raw = Uint8Array.from({ length: n }, (_, i) => (i * 37 + 251) % 256);
      const text = toText(raw.buffer);
      expect(text).toBe(Buffer.from(raw).toString("base64url"));
      expect([...toBytes(text)]).toEqual([...raw]);
    }
  });

  it("gives the browser bytes, and the Console text", async () => {
    let asked: Record<string, never> | null = null;
    const r = {
      clientDataJSON: bytes(1), attestationObject: bytes(255, 254), getTransports: () => ["internal"],
      authenticatorData: bytes(3), signature: bytes(4), userHandle: null as ArrayBuffer | null,
    };
    const made = { id: "_w", rawId: bytes(255), type: "public-key", authenticatorAttachment: "platform", response: r };
    const take = async (o: { publicKey: Record<string, never> }) => ((asked = o.publicKey), made);
    vi.stubGlobal("navigator", { credentials: { create: take, get: take } });
    const o = { challenge: "AQI", rp: { name: "n" }, user: { id: "Aw", name: "a", displayName: "a" }, pubKeyCredParams: [], authenticatorSelection: { userVerification: "required" }, excludeCredentials: [{ id: "BA", type: "public-key" }] };
    const out = await makePasskey(o as CreateJson);
    // The rules of the Console reach the browser, and not only the bytes.
    expect(asked).toMatchObject({ rp: { name: "n" }, authenticatorSelection: { userVerification: "required" }, challenge: new Uint8Array([1, 2]), user: { id: new Uint8Array([3]) }, excludeCredentials: [{ id: new Uint8Array([4]) }] });
    expect(out).toEqual({
      id: "_w", rawId: "_w", type: "public-key", authenticatorAttachment: "platform", clientExtensionResults: {},
      response: { clientDataJSON: "AQ", attestationObject: "__4", transports: ["internal"] },
    });
    expect(await usePasskey({ challenge: "AQI", rpId: "x.test", userVerification: "required" })).toMatchObject({ response: { signature: "BA", userHandle: null } });
    expect(asked).toMatchObject({ rpId: "x.test", userVerification: "required" });
    r.userHandle = bytes(9);
    expect(await usePasskey({ challenge: "AQI" })).toMatchObject({ response: { userHandle: "CQ" } });
    vi.unstubAllGlobals();
  });

  it("a server and an old browser have no passkeys", () => {
    expect(hasPasskeys()).toBe(false);
  });

  it("one line for a cancel, a time-out and a device with no passkey", () => {
    const e = Object.assign(new Error("x"), { name: "NotAllowedError" });
    expect(promptWords(e, "use")).toMatch(/^No passkey was used/);
    expect(promptWords(e, "make")).toBe("No passkey was made. Try again.");
    expect(promptWords(Object.assign(new Error("x"), { name: "InvalidStateError" }), "make")).toContain("already");
    for (const odd of [null, "x", new TypeError("secret")]) expect(promptWords(odd, "use")).toBe("This browser could not use a passkey. Try again.");
  });
});
