/**
 * The logo of a Studio app (STU-LOGO, task 5588): its picture URL and the two
 * writes. The gateway holds the checks (`routes/studio/logo.py`): the owner,
 * the cooldown, the bill and the image rules. This module only sends.
 *
 * Pure of React. Fence: `LogoMenu.test.tsx` ("the logo writes"), with the bodies that the route sends.
 */

/** The stamp that `manifest.logo` and the summary of a package carry. */
export const LOGO_STAMP = /^[0-9a-f]{12}$/;

/** The one sentence of a write that failed with no text from the server. */
export const LOGO_FAILED = "The logo could not be made now. Try again in a moment.";

/**
 * The words while the gateway may still make the logo (PR 4187 re-review). The fetch of the BFF
 * stops at 300 s with no headers, and the gateway goes on to make, bill and keep the logo. So the
 * BFF answers this code, and the menu waits for the draft poll to show the new stamp.
 */
export const LOGO_PENDING = "Still making the logo. It shows here when it is ready.";
export const LOGO_PENDING_CODE = "logo_pending";

export type LogoSize = 64 | 256;

/** The URL of the PNG, or null for a package with no stamp. The stamp busts the cache. */
export function logoUrl(pkg: string, stamp: string | null | undefined, size: LogoSize = 64): string | null {
  if (!stamp || !LOGO_STAMP.test(stamp)) return null;
  return `/api/studio/packages/${encodeURIComponent(pkg)}/logo?size=${size}&v=${stamp}`;
}

export type LogoResult =
  | { ok: true; stamp: string; manifestHash: string | null }
  | { ok: false; message: string; pending?: true };

const isObject = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);

/** The sentence of a refusal: `detail.message`, or `detail` as text, else the fallback. */
export function refusalText(body: unknown, fallback = LOGO_FAILED): string {
  const detail = isObject(body) ? body.detail : null;
  if (typeof detail === "string" && detail.trim()) return detail.trim();
  if (isObject(detail) && typeof detail.message === "string" && detail.message.trim()) return detail.message.trim();
  return fallback;
}

async function answer(res: Response): Promise<LogoResult> {
  const body: unknown = await res.json().catch(() => ({}));
  const detail = isObject(body) ? body.detail : null;
  if (!res.ok && isObject(detail) && detail.code === LOGO_PENDING_CODE) {
    return { ok: false, pending: true, message: LOGO_PENDING };
  }
  if (!res.ok) return { ok: false, message: refusalText(body) };
  const stamp = isObject(body) && typeof body.logo === "string" && LOGO_STAMP.test(body.logo) ? body.logo : null;
  if (!stamp) return { ok: false, message: LOGO_FAILED };
  return { ok: true, stamp, manifestHash: typeof (body as Record<string, unknown>).manifest_hash === "string" ? String((body as Record<string, unknown>).manifest_hash) : null };
}

/** Make a logo with the picture service. The server charges one picture. */
export async function makeLogo(pkg: string, hint = "", fetchImpl: typeof fetch = fetch): Promise<LogoResult> {
  try {
    const res = await fetchImpl(`/api/studio/packages/${encodeURIComponent(pkg)}/logo`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ hint }),
    });
    return await answer(res);
  } catch {
    // The connection dropped after the send. The gateway can still make, bill and keep the logo, so this waits for
    // the draft poll, and the limit of the menu ends the wait (task 6691).
    return { ok: false, pending: true, message: LOGO_PENDING };
  }
}

/** Keep an image of the member as the logo. The body is the file's bytes. */
export async function uploadLogo(pkg: string, file: Blob, fetchImpl: typeof fetch = fetch): Promise<LogoResult> {
  try {
    const res = await fetchImpl(`/api/studio/packages/${encodeURIComponent(pkg)}/logo`, {
      method: "PUT", headers: { "Content-Type": "application/octet-stream" }, body: file,
    });
    return await answer(res);
  } catch {
    return { ok: false, message: "The image could not be sent. Try again." };
  }
}
