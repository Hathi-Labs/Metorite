// Make one member of a customer's organization an owner — the pure rules.
// Task 6438 (AROH-OPS "Make owner").
//
// ⚠️ Pure, and safe for a client file to import. It holds no credential. The
// BFF route `api/operator/members/make-owner` and the roster in `Actions.tsx`
// both read it, so the two cannot disagree on a rule or a sentence.
//
// The act ADDS an owner. It never demotes or removes anybody. The Console
// makes the person a registry owner, and then the gateway adds the tenant
// `owner` role to the roles the person holds.

import type { BrandKey } from "./brand";
import type { MemberRow } from "./format";
import { operatorRank } from "./memberRemove";
import type { Whoami } from "./whoami";

/** The statuses that can take the owner role. An invited person may: the
 *  role holds, and the membership turns active at the first sign-in. A
 *  removed or suspended person may not, and both doors answer 409. */
const ELIGIBLE = new Set(["active", "invited"]);

/**
 * Does this roster row offer "Make owner"? Only on the Aroh brand, only for
 * a row that is not an owner now, and only for an active or invited person.
 *
 * ⚠️ Metorite shows no button. Its gateway leaves the act off (an unset
 * `GATEWAY_OPERATOR_ACTS` keeps `member_make_owner` out), and on Metorite the
 * customer's own admin gives roles in the app.
 */
export function showMakeOwner(m: MemberRow, brand: BrandKey): boolean {
  return brand === "aroh" && m.role !== "owner" && ELIGIBLE.has(m.status);
}

/** The question of the confirm step. It names the person and the org,
 *  because at 390px the email column has scrolled out of view. */
export function makeOwnerPrompt(email: string, slug: string): string {
  return (
    `Make ${email} an owner of ${slug}? They get full control of the ` +
    `company in the app. The owners it has now stay owners.`
  );
}

export type MakeOwnerRequest = { slug: string; email: string };

/** Read and check the BFF body. The confirmation must equal the address
 *  verbatim, as at the member remove. */
export function readMakeOwnerRequest(
  body: unknown,
): { ok: true; req: MakeOwnerRequest } | { ok: false; error: string } {
  const b = (typeof body === "object" && body !== null ? body : {}) as Record<
    string,
    unknown
  >;
  const str = (v: unknown) => (typeof v === "string" ? v.trim() : "");
  const slug = str(b.org_slug);
  const email = str(b.email);
  if (!slug) return { ok: false, error: "org_slug is required" };
  if (!email.includes("@")) return { ok: false, error: "email is required" };
  if (str(b.confirm) !== email) {
    return {
      ok: false,
      error: "confirm must equal the member's email address, verbatim",
    };
  }
  return { ok: true, req: { slug, email } };
}

/**
 * May this caller make an owner? Null means yes, and a string is the reason
 * for the 403. EDITOR, the rank of the other member doors, and the Console's
 * matrix row for `POST /registry/members/make-owner`.
 *
 * 🔴 The BFF must decide this BEFORE the gateway call, because the gateway
 * door trusts this console's token for every caller.
 *
 * ⚠️ The break-glass caller is admitted. That token bypasses the matrix on
 * the Console too, so a refusal here would be a second policy for one token.
 */
export function mayMakeOwner(who: Whoami): string | null {
  if (who.method === "breakglass") return null;
  if (operatorRank(who.role) < operatorRank("editor")) {
    return "making an owner needs the editor role or higher";
  }
  return null;
}

function parse(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

/** The one line the roster shows for a success: both results, by plane. */
export function makeOwnerSummary(email: string, text: string): string {
  const body = parse(text) as {
    registry?: { changed?: unknown };
    tenant?: { changed?: unknown; roles?: unknown };
  } | null;
  const registry =
    body?.registry?.changed === false ? "already a billing owner" : "billing owner now";
  const roles = Array.isArray(body?.tenant?.roles)
    ? (body?.tenant?.roles as unknown[]).filter((r) => typeof r === "string").join(", ")
    : "";
  const tenant =
    body?.tenant?.changed === false
      ? "already an owner"
      : `owner now${roles ? ` (roles: ${roles})` : ""}`;
  return `${email} is an owner. Console: ${registry}. App: ${tenant}.`;
}

/** Did a failed press leave the planes split (the Console wrote, the app did
 *  not)? The BFF marks that answer `split: true`. The roster then keeps the
 *  button on the row, so the operator can press again at once. */
export function isSplitAnswer(text: string): boolean {
  const body = parse(text) as { split?: unknown } | null;
  return body !== null && typeof body === "object" && body.split === true;
}

/**
 * Does this row offer "Make owner" NOW, on this screen? `made` holds the rows
 * made owner on this screen, and `split` the rows a failed press left split.
 * A split row keeps the button although its registry role is owner, so the
 * operator can finish the act at once (review P1). A row made owner here
 * loses it.
 */
export function rowOffersMakeOwner(
  m: MemberRow,
  brand: BrandKey,
  made: string[],
  split: string[],
): boolean {
  if (made.includes(m.email)) return false;
  if (split.includes(m.email)) return brand === "aroh" && ELIGIBLE.has(m.status);
  return showMakeOwner(m, brand);
}
