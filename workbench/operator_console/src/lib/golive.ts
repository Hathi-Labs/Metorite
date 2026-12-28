// The setup steps between an empty console and a served customer, each one
// judged from the live catalog. The AI page shows the open ones above its
// table, one short line each, until all are done.
//
// ⚠️ A step that this console cannot check is `info`, never `done`. A green
// that nobody measured is a lie.
//
// ⚠️ Each judgement comes from its own module. The tier step is
// `tierNextStep` (fallback.ts), so this list and the table cannot disagree.
//
// 📌 The last old step named two settings of the customer's box. This page
// cannot see a box, so it left the list with the redesign (G19).

import type { AiCatalog } from "./contract";
import type { OrgRow } from "./format";
import { type ChainContext, tierNextStep } from "./fallback";
import { hasVendorPrice } from "./modelSearch";
import { armedProviders, identityLabel, reportsCost } from "./providers";

export type StepState = "done" | "partial" | "todo" | "info";

export type GoLiveStep = {
  key: "keys" | "models" | "tiers" | "prices" | "customer";
  /** What to do, in one short line. */
  title: string;
  state: StepState;
  /** What is true now, in at most ten words. */
  detail: string;
  /** Where the act is. It opens the thing, not only its page. */
  href: string;
};

/** Whether every live customer can actually be served — step 5's judgement.
 *
 * 🔴 **A customer with no `cc_live_` key cannot be served at all.** Their
 * deployment presents that key to the Router on every AI call. This step was
 * `info` forever, with the comment "the catalog read does not carry balances
 * or keys", so it could never go green and never go red. `hathi-labs-llp` was
 * provisioned and ran for weeks with zero keys, and nothing anywhere said so.
 * Measured 2026-09-21. `GET /orgs` carries the count now.
 *
 * ⚠️ **`undefined` is NOT zero.** A Console predating the field sends nothing,
 * and reading that as "no key" would put a red step on a customer who may well
 * have one. Unknown stays `info`, which is what it was.
 *
 * ⚠️ **Only ACTIVE organizations are judged.** A suspended or cancelled
 * customer needs no key, and nagging for one sends an operator to do work
 * that changes nothing — `reportsCost`'s argument, one surface over.
 */
export function customersWithoutKeys(
  orgs: OrgRow[] | undefined,
): { known: boolean; missing: string[]; live: number } {
  if (!orgs || orgs.length === 0) return { known: false, missing: [], live: 0 };
  const live = orgs.filter((o) => o.status === "active");
  // One organization that did not carry the field is enough to make the
  // whole answer unknown: a partial read must not read as a whole one.
  const known = live.every((o) => typeof o.live_keys === "number");
  if (!known) return { known: false, missing: [], live: live.length };
  return {
    known: true,
    missing: live.filter((o) => (o.live_keys ?? 0) === 0).map((o) => o.slug),
    live: live.length,
  };
}

const n = (count: number, one: string, many: string) => `${count} ${count === 1 ? one : many}`;

/** The steps, judged. Pure, so `golive.test.ts` can hold every state. */
export function goLiveSteps(cat: AiCatalog, orgs?: OrgRow[]): GoLiveStep[] {
  // AROH-4c (review P1): a vendor that signs with the platform's identity is
  // armed with no row.
  const signed = (cat.machineIdentityVendors ?? []).filter((v) => !armedProviders(cat.accounts).includes(v));
  const armed = [...armedProviders(cat.accounts), ...signed];
  const declared = cat.models.filter((m) => m.declared);
  // 🔴 A vendor that states the cost of each call needs no price from us
  // (migration 031). To ask for one sends a person to do work for nothing.
  const unpriced = declared.filter((m) => !hasVendorPrice(m) && !reportsCost(m.provider, m.kinds));

  const ctx: ChainContext = { models: cat.models, armed };
  const tiers = tierNextStep(cat.tiers, ctx);

  // Priced and free both count as DECIDED. `unpriced` is the omission. The
  // price is on the tier and its job, because that is what a customer buys.
  const decided = new Set(cat.tierRates.filter((r) => r.mode !== "unpriced").map((r) => `${r.tier}::${r.task}`));
  const bound = cat.tiers.flatMap((t) => t.jobs.filter((j) => j.chain.length > 0).map((j) => `${t.slug}::${j.task}`));
  const open = bound.filter((k) => !decided.has(k));
  const keys = customersWithoutKeys(orgs);

  return [
    {
      key: "keys",
      title: "Add a vendor key",
      state: cat.accountsKnown && armed.length > 0 ? "done" : "todo",
      // ⚠️ A read that failed is not the fact "no key exists".
      detail: !cat.accountsKnown
        ? "The keys did not load, so this is not known."
        : armed.length > 0
          ? `Keys for ${[...armedProviders(cat.accounts), ...signed.map(identityLabel)].join(", ")}.`
          : "With no key, every AI call fails.",
      href: "/ai/models",
    },
    {
      key: "models",
      title: declared.length === 0 || unpriced.length === 0 ? "Add a model" : `Enter ${n(unpriced.length, "vendor price", "vendor prices")}`,
      state: declared.length === 0 ? "todo" : unpriced.length > 0 ? "partial" : "done",
      detail:
        declared.length === 0
          ? "A tier has nothing to use."
          : unpriced.length > 0
            ? "The cost of these models is not known."
            : `${n(declared.length, "model", "models")}, each with a cost.`,
      href: "/ai/models",
    },
    {
      key: "tiers",
      title: tiers.title,
      // The table's own verdict.
      state: tiers.tone === "ok" ? "done" : tiers.tone === "warn" ? "partial" : "todo",
      detail: tiers.tone === "danger" ? "The first call fails." : tiers.tone === "warn" ? "If the model stops, the tier stops." : "Each one can serve.",
      href: tierHref(tiers.tier ?? cat.tiers.find((t) => t.registered)?.slug),
    },
    // The price of a credit comes first: with none, no page can show rupees
    // and a bank transfer has no number of credits.
    bound.length === 0 || open.length === 0
      ? {
          key: "prices",
          title: "Set the credit price",
          state: bound.length === 0 ? "info" : cat.creditPrice ? "done" : "partial",
          detail: bound.length === 0 ? "No tier has a model yet." : cat.creditPrice ? "Every tier has a decided price." : "A credit has no rupee price.",
          href: "/ai?edit=credit",
        }
      : {
          key: "prices",
          title: `Price ${n(open.length, "tier", "tiers")}`,
          state: decided.size === 0 ? "todo" : "partial",
          detail: `${open.length === 1 ? "It answers and bills" : "They answer and bill"} nothing.`,
          href: tierHref(open[0].split("::")[0]),
        },
    {
      key: "customer",
      title: keys.missing.length === 1 ? `Issue a key for ${keys.missing[0]}` : `Issue ${n(keys.missing.length, "customer key", "customer keys")}`,
      state: !keys.known ? "info" : keys.missing.length === 0 ? "done" : "todo",
      detail: !keys.known
        ? "Not known here."
        : keys.missing.length === 0
          ? "Every active customer has a key."
          : `No AI for ${keys.missing.slice(0, 3).join(", ")}${keys.missing.length > 3 ? "…" : ""}.`,
      // The list does not mark them, so go to the first one. The next follows.
      href: keys.missing.length > 0 ? `/customers/${keys.missing[0]}` : "/",
    },
  ];
}

/** The address that opens the drawer of one tier. */
export function tierHref(slug: string | undefined): string {
  return slug ? `/ai?tier=${encodeURIComponent(slug)}` : "/ai";
}

export const isOpen = (s: GoLiveStep): boolean => s.state === "todo" || s.state === "partial";

/** One line when no step is open. Null while one is, so the list stays up. */
export function railSummary(steps: GoLiveStep[]): string | null {
  return steps.some(isOpen) ? null : "Setup is done.";
}
