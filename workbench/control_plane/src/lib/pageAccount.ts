// ── The organization and the member that this page was opened for (MT-1k) ───
//
// **A new page that saves uses this helper.** Spread `pageAccountHeaders()` into
// the headers of the save. The gateway then compares the two values with the
// session (`project-docs/specs/saas_multitenancy.md` §11 MT-1k).
//
// `AccessProvider` gives each good access answer to `fixPageAccount`. The FIRST
// one that names an organization and a member fixes the values for the life of
// the document. A later answer changes nothing, from the timer or `refresh()`.
//
// ⚠️ The values live in the memory of this module only. Do not store them, and do
// not fill them in from a session: a value that is not of this page says nothing
// about this page. No server route imports this module itself.

import type { Access } from "@/lib/access";
import { oneId, PAGE_MEMBER_HEADER, PAGE_ORG_HEADER } from "@/lib/pageAccountHeaders";

let fixed: { organization: string; member: string } | null = null;

/**
 * Keep the account of the first complete answer. An answer with no organization
 * fixes nothing. A strange answer fixes nothing too, and it never throws,
 * because `AccessProvider` calls this while it draws the page.
 */
export function fixPageAccount(access: Pick<Access, "user_id" | "organization">): void {
  if (fixed) return;
  try {
    const organization = oneId(access.organization?.id);
    const member = oneId(access.user_id);
    if (organization && member) fixed = { organization, member };
  } catch {
    // The page works on, and its saves name nothing.
  }
}

/** The two headers of a save, or none before the first complete answer. */
export function pageAccountHeaders(): Record<string, string> {
  return fixed ? { [PAGE_ORG_HEADER]: fixed.organization, [PAGE_MEMBER_HEADER]: fixed.member } : {};
}

/** For a test only: a new page load. */
export function resetPageAccountForTest(): void {
  fixed = null;
}
