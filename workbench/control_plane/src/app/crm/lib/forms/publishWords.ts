// ── What a publish shows first (CRM-M10 WF-6a, task 5905) ───────────────────
//
// The chat saves a draft with no card, so this confirm is the look of the
// member at what goes public: where visitors are sent, who owns the new
// records, and who answers privacy mail. The publish then names the version
// that the confirm showed. A form that changed since answers 409.

import { withoutBidi } from "@/lib/bidi";
import { nameOf, partsOf } from "./landing";
import type { Form } from "./types";

export const PENDING_STAYS = "Your changes that are not published do not go live with this. Press Update after it.";
export const LIVE_WORDS = "Anyone with the link can send you a submission.";

/** Text of a form on one line, with no mark that can turn its letters around. */
export const plain = (value: string) => withoutBidi(value).replace(/[\s\u200B-\u200D\u2060\uFEFF]+/g, " ").trim();

/** The host of an address, and the address. A letter that does not show, or that is not plain, reads as its code. */
export function pageOf(url: string): { host: string; address: string } {
  try {
    const read = new URL(url);
    return { host: read.hostname, address: read.href };
  } catch {
    return { host: "A page that cannot be read", address: plain(url) };
  }
}

/** The lines of the confirm of a publish or a resume. The host stands alone on its line. */
/** With `landingOn` (the company's flag), the line of a landing page names each part in page order (WF-4). */
export function publishWords(form: Form, landingOn = false): string {
  const out = [LIVE_WORDS];
  if (form.landing) {
    const parts = partsOf(form.landing).map((p) => {
      const words = p.kind === "picture" ? p.alt : p.title;
      const title = plain(typeof words === "string" ? words : "");
      return title ? `${nameOf(p)} (${title})` : nameOf(p);
    });
    const names = landingOn ? `: ${parts.join(", ")}` : "";
    out.push(`This is a landing page with ${form.landing.parts.length} parts${names}. Read it in the preview first.`);
  }
  if (form.thank_you.kind === "redirect") {
    const page = pageOf(form.thank_you.url);
    out.push("", "After they send it, visitors go to:", page.host, page.address);
  }
  const rule = form.owner_rule;
  out.push("", `New records go to ${(rule.kind === "member" ? [rule.email] : rule.emails).map(plain).join(", ")}.`);
  // "Depends on an answer" can give the answers of one choice to another owner (WF-2b).
  for (const each of form.routing?.rules ?? []) {
    if (each.owner_rule) out.push(`The answer “${plain(each.choice)}” goes to ${plain(each.owner_rule.email)}.`);
  }
  const contact = plain(form.privacy_contact ?? "");
  if (contact) out.push(`Privacy requests go to ${contact}.`);
  // WF-3c: a publish makes the saved form live, and leaves the draft of it alone.
  if (form.pending) out.push("", PENDING_STAYS);
  return out.join("\n");
}

/** True when a publish asks first: the first time, and each time for a landing page or a page that visitors are sent to. */
export function publishAsks(form: Form, asked: boolean): boolean {
  return !asked || form.thank_you.kind === "redirect" || !!form.landing;
}
