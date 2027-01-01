// ── The names that a save carries for its page (MT-1k) ─────────────────────
//
// A save names the organization that its page was opened for. The page adds the
// two values (`lib/pageAccount.ts`). `lib/gateway.ts` checks their shape, passes
// them on and adds the page mark. The gateway compares them with the session
// (`packages/acb_auth/acb_auth/page_org_check.py`).
//
// This file is pure: names, one shape check and one reading of the refusal. The
// server and the browser both import it, so it holds no value of a page.

export const PAGE_ORG_HEADER = "X-Expected-Organization";
export const PAGE_MEMBER_HEADER = "X-Expected-Member";
/** Only `lib/gateway.ts` sets the mark. `pageAccountHeaders.test.ts` holds that. */
export const PAGE_MARK_HEADER = "X-Page-Call";
export const PAGE_MARK = "1";

/** The code of a save that the gateway refused for its organization. */
export const OTHER_ORGANIZATION = "other_organization";
/** The sentence of that refusal, for a place that draws its own words. It is the
 *  one of the gateway, and `pageAccountHeaders.test.ts` holds the two together. */
export const OTHER_ORGANIZATION_TEXT =
  "Your account changed since you opened this page, so nothing was saved. " +
  "Copy your text, then load the page again.";

const ID_CHARS = 36;
const ID = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;

/**
 * One plain UUID in lower case, or null. The length comes first, so a long text
 * meets no pattern. Two values of one header arrive with a comma, so they give null.
 */
export function oneId(value: unknown): string | null {
  if (typeof value !== "string" || value.length !== ID_CHARS) return null;
  const id = value.toLowerCase();
  return ID.test(id) ? id : null;
}

/** The sentence of a refusal `other_organization`, or null for each other `detail`. */
export function otherOrganizationText(detail: unknown): string | null {
  const d = detail as { code?: unknown; message?: unknown } | null | undefined;
  return d && typeof d === "object" && d.code === OTHER_ORGANIZATION && typeof d.message === "string"
    ? d.message
    : null;
}
