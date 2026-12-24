/**
 * The graphics of a Studio app (STU-ART-4, task 6547): the list from the draft manifest, the picture URL and the
 * three writes. The gateway holds the checks (`routes/studio/art.py`): the owner, the cooldown, the bill, the caps
 * and the image rules. This module only sends.
 *
 * Pure of React. Fence: `GraphicsSheet.test.tsx`.
 */
import { refusalText } from "./logoApi";

export const ART_KINDS = ["icon", "illustration", "banner", "cover"] as const;
export type ArtKind = (typeof ART_KINDS)[number];

export const ART_KIND_LABELS: Record<ArtKind, string> = {
  icon: "Icon", illustration: "Illustration", banner: "Banner", cover: "Cover",
};

/** The name of a graphic, as `art.NAME_RE` of the gateway. */
export const ART_NAME = /^[a-z][a-z0-9_]{0,39}$/;
/** The hint of a name that the gateway would refuse. */
export const ART_NAME_HINT = "Use a to z, 0 to 9 and _, and start with a letter.";
/** The largest image of an upload (`art.MAX_UPLOAD_BYTES`). */
export const ART_UPLOAD_BYTES = 4 * 1024 * 1024;
export const ART_TOO_LARGE = "The image is too large. Use one under 4 MB.";

export const ART_FAILED = "The picture could not be made now. Try again in a moment.";
/** The words while the gateway may still make the picture (the BFF answers this code at its time bound). */
export const ART_PENDING = "Still making the picture. It shows here when it is ready.";
export const ART_PENDING_CODE = "art_pending";

export interface Graphic {
  name: string;
  stamp: string;
  kind: ArtKind;
}

const isObject = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);

/** The graphics of a draft manifest, by name. An entry of another shape is left out. */
export function graphicsOf(manifest: unknown): Graphic[] {
  const found = isObject(manifest) ? manifest.assets : null;
  if (!isObject(found)) return [];
  return Object.keys(found).sort().flatMap((name) => {
    const ref = found[name];
    if (!ART_NAME.test(name) || !isObject(ref) || typeof ref.stamp !== "string") return [];
    const kind = ART_KINDS.find((k) => k === ref.kind);
    return kind ? [{ name, stamp: ref.stamp, kind }] : [];
  });
}

const base = (pkg: string, name: string) =>
  `/api/studio/packages/${encodeURIComponent(pkg)}/assets/${encodeURIComponent(name)}`;

/** The URL of the draft's picture. The stamp busts the cache. */
export function artUrl(pkg: string, g: Pick<Graphic, "name" | "stamp">): string {
  return `${base(pkg, g.name)}?view=draft&v=${encodeURIComponent(g.stamp.slice(0, 12))}`;
}

export type ArtResult = { ok: true } | { ok: false; message: string; pending?: true };

async function answer(res: Response, fallback: string): Promise<ArtResult> {
  if (res.ok) return { ok: true };
  const body: unknown = await res.json().catch(() => ({}));
  const detail = isObject(body) ? body.detail : null;
  if (isObject(detail) && detail.code === ART_PENDING_CODE) return { ok: false, pending: true, message: ART_PENDING };
  return { ok: false, message: refusalText(body, fallback) };
}

async function send(
  url: string, init: RequestInit, fallback: string, fetchImpl: typeof fetch,
  dropped: ArtResult = { ok: false, message: fallback },
): Promise<ArtResult> {
  try {
    return await answer(await fetchImpl(url, init), fallback);
  } catch {
    return dropped;
  }
}

/** Make one graphic with the picture service. The server charges one picture. */
export function makeArt(
  pkg: string, name: string, kind: ArtKind, subject: string, fetchImpl: typeof fetch = fetch,
): Promise<ArtResult> {
  return send(base(pkg, name), {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ kind, subject }),
    // A dropped connection after the send: the gateway can still make, bill and keep the picture (task 6691).
  }, ART_FAILED, fetchImpl, { ok: false, pending: true, message: ART_PENDING });
}

/** Keep an image of the member under a name. The body is the file's bytes. It is free. */
export function uploadArt(
  pkg: string, name: string, kind: ArtKind, file: Blob, fetchImpl: typeof fetch = fetch,
): Promise<ArtResult> {
  if (file.size > ART_UPLOAD_BYTES) return Promise.resolve({ ok: false, message: ART_TOO_LARGE });
  return send(`${base(pkg, name)}?kind=${kind}`, {
    method: "PUT", headers: { "Content-Type": "application/octet-stream" }, body: file,
  }, "The image could not be sent. Try again.", fetchImpl);
}

/** Take a graphic out of the draft. */
export function deleteArt(pkg: string, name: string, fetchImpl: typeof fetch = fetch): Promise<ArtResult> {
  return send(base(pkg, name), { method: "DELETE" }, "The graphic could not be deleted. Try again.", fetchImpl);
}
