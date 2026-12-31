// The passkey calls of the browser, for the sign-in page.
//
// WebAuthn speaks in bytes and the Console speaks in base64url, with no padding.
// This file converts, and it decides nothing. It holds no secret: the challenge
// is public, and the private key never leaves the device.

export function toText(bytes: ArrayBuffer): string {
  let s = "";
  for (const b of new Uint8Array(bytes)) s += String.fromCharCode(b);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export function toBytes(text: string): Uint8Array<ArrayBuffer> {
  const raw = atob(text.replace(/-/g, "+").replace(/_/g, "/"));
  const out = new Uint8Array(raw.length);
  for (let i = 0; i < raw.length; i += 1) out[i] = raw.charCodeAt(i);
  return out;
}

type Listed = { id: string; type: "public-key"; transports?: AuthenticatorTransport[] };
type Challenge = { challenge: string };
export type CreateJson = Challenge &
  Omit<PublicKeyCredentialCreationOptions, "challenge" | "user" | "excludeCredentials"> & {
    user: { id: string; name: string; displayName: string };
    excludeCredentials?: Listed[];
  };
export type GetJson = Challenge &
  Omit<PublicKeyCredentialRequestOptions, "challenge" | "allowCredentials"> & { allowCredentials?: Listed[] };

const listed = (all: Listed[] | undefined) => all?.map((c) => ({ ...c, id: toBytes(c.id) }));

/** False in an old browser, and on a page that is not secure. */
export const hasPasskeys = (): boolean =>
  typeof window !== "undefined" && typeof window.PublicKeyCredential === "function" && Boolean(navigator.credentials);

const head = (c: PublicKeyCredential) => ({
  id: c.id,
  rawId: toText(c.rawId),
  type: c.type,
  authenticatorAttachment: c.authenticatorAttachment,
  clientExtensionResults: {},
});

export async function makePasskey(o: CreateJson): Promise<object> {
  const made = (await navigator.credentials.create({
    publicKey: {
      ...o,
      challenge: toBytes(o.challenge),
      user: { ...o.user, id: toBytes(o.user.id) },
      excludeCredentials: listed(o.excludeCredentials),
    },
  })) as PublicKeyCredential;
  const r = made.response as AuthenticatorAttestationResponse;
  return {
    ...head(made),
    response: {
      clientDataJSON: toText(r.clientDataJSON),
      attestationObject: toText(r.attestationObject),
      transports: r.getTransports?.() ?? [],
    },
  };
}

export async function usePasskey(o: GetJson): Promise<object> {
  const got = (await navigator.credentials.get({
    publicKey: { ...o, challenge: toBytes(o.challenge), allowCredentials: listed(o.allowCredentials) },
  })) as PublicKeyCredential;
  const r = got.response as AuthenticatorAssertionResponse;
  return {
    ...head(got),
    response: {
      clientDataJSON: toText(r.clientDataJSON),
      authenticatorData: toText(r.authenticatorData),
      signature: toText(r.signature),
      userHandle: r.userHandle ? toText(r.userHandle) : null,
    },
  };
}

/** The name of a new passkey, so that a person knows which one to remove: "Chrome on
 *  Windows". A phone or a key at the computer is not that computer, so it says so. */
export function deviceName(credential: object, agent: string, touches = 0): string {
  if ((credential as { authenticatorAttachment?: unknown }).authenticatorAttachment === "cross-platform") return "Phone or security key";
  const pick = (list: [RegExp, string][]) => list.find(([mark]) => mark.test(agent))?.[1];
  // Safari on an iPad says that it is a Mac, and no Mac has a touch screen.
  // Each browser also names the ones before it, so the order decides.
  const browser = pick([[/Edg/, "Edge"], [/Firefox|FxiOS/, "Firefox"], [/Chrome|CriOS/, "Chrome"], [/Safari/, "Safari"]]);
  const system = pick([[/iPhone/, "iPhone"], [/iPad/, "iPad"], [/Android/, "Android"], [/Windows/, "Windows"], [/Mac OS/, touches > 1 ? "iPad" : "Mac"], [/CrOS/, "ChromeOS"], [/Linux/, "Linux"]]);
  return browser && system ? `${browser} on ${system}` : (browser ?? system ?? "Passkey");
}

/** Why the browser gave no passkey.
 *
 * ⚠️ A cancel, a time-out and a device with no passkey give the SAME error, on
 * purpose: a page must not learn which passkeys a device holds. So one line
 * serves the three. */
export function promptWords(e: unknown, act: "use" | "make" | "more"): string {
  const name = e instanceof Error || (typeof e === "object" && e !== null) ? (e as { name?: unknown }).name : null;
  if (act !== "use") {
    if (name === "InvalidStateError") {
      return `This device has your passkey already. ${act === "make" ? "Sign in with it." : "Add one on another device."}`;
    }
    return name === "NotAllowedError" ? "No passkey was made. Try again." : "This browser could not make a passkey. Try again.";
  }
  return name === "NotAllowedError"
    ? "No passkey was used. Try again. If you never made one, use a code."
    : "This browser could not use a passkey. Try again.";
}
