// The Activity page in words — WS-50 slice 5.
//
// 🔴 **Why.** The Activity page printed raw action codes ("org.lifecycle",
// "catalog.tier_rate") and each row's detail as a JSON blob. A person read
// both by decoding them. This file gives each code a sentence and each detail
// a line of "name: value" pairs. The code stays in a tooltip for a search.
//
// ⚠️ Pure functions only. `activityWords.test.ts` is the fence.

/** The shared key names nobody, so a person must see that at once. */
export const SHARED_TOKEN_WORDS = "Shared token";

export const ACTION_WORDS: Record<string, string> = {
  refused: "Refused",
  "org.provision": "Created a customer",
  "org.lifecycle": "Suspended, cancelled, or another state",
  "org.clean_start": "Gave a customer a clean start on a free trial",
  "org.rename": "Renamed a customer",
  "org.purge": "Purged a customer's data",
  "org.act_asked": "Asked for an act in the app of a customer",
  "org.act_done": "Did an act in the app of a customer",
  "org.act_failed": "Could not do an act in the app of a customer",
  "org.act_unconfirmed": "Could not confirm an act in the app of a customer",
  "org.form_close_asked": "Asked to close a public web form",
  "org.form_closed": "Closed a public web form",
  "org.form_close_failed": "Could not close a public web form",
  "org.form_close_unconfirmed": "Could not confirm that a public web form closed",
  "subscription.activate_manual": "Started a paid plan",
  "credits.grant": "Added credits",
  "credits.requested": "Asked for credits",
  "credits.asked": "Asked an admin for credits",
  "credits.starter": "Added starter credits",
  "credits.starter_skipped": "Skipped starter credits",
  "seat.assign": "Gave a seat",
  "seat.tier_change": "Changed a seat tier",
  "seat.tier_schedule": "Scheduled a lower seat tier",
  "seat.tier_cancel": "Cancelled a scheduled seat tier",
  "seat.tier_blocked": "Could not lower a seat tier, because the tier is full",
  "seat.tier_dropped": "Dropped a waiting seat tier change, because the seat had changed",
  "seat.release": "Released a seat",
  "seat.count": "Changed the seat count",
  "app.set": "Changed a customer's Aroh seats",
  "app.connection.settings": "Changed the Aroh settings",
  "app.connect": "Connected Aroh",
  "app.disconnect": "Disconnected Aroh",
  "member.add": "Added a member",
  "member.domain_join": "Joined by domain",
  "member.make_owner": "Made a member the owner",
  "member.remove": "Removed a member",
  "key.issue": "Issued an API key",
  "key.revoke": "Revoked an API key",
  "deployment.register": "Registered a server",
  "deployment_key.mint": "Made a server key",
  "deployment_key.grant": "Gave a server key more access",
  "discount.issue": "Created a discount code",
  "discount.redeem": "Used a discount code",
  "order.create": "Started a payment",
  "payment.captured": "Payment received",
  "payments.amount_mismatch": "Payment amount did not match",
  "payments.attempt_failed": "Payment failed",
  "payments.capture_after_terminal": "Payment arrived after the order closed",
  "payments.webhook_unknown_order": "Payment for an unknown order",
  "payments.redeem_attempt": "Tried a discount code",
  "catalog.binding": "Changed a tier's models",
  "catalog.unbind": "Took a tier off the air",
  "catalog.capability": "Declared a model",
  "catalog.capability_removed": "Removed a model",
  "catalog.profile": "Saved a model's details",
  "catalog.tier_rate": "Changed a tier's price",
  "catalog.tier_margin": "Changed a tier's profit goal",
  "catalog.credit_price": "Changed the credit price",
  "provider.credential.install": "Installed a vendor key",
  "provider.credential.revoke": "Removed a vendor key",
  "provider.credential.move": "Moved a vendor key",
  "operator.elevate": "Raised own access for a while",
  "operator.elevate_close": "Ended own raised access",
  "operator.signin": "Signed in",
  "operator.signout": "Signed out",
  "operator.add": "Added an operator",
  "catalog.chat_try": "Tried a chat model",
  "catalog.decide_try": "Tried a decision model",
  "catalog.transcribe_try": "Tried a speech model",
  "catalog.vision_try": "Tried a vision model",
  "catalog.feed_sync": "Fetched the vendor price list",
  "provider.health.check": "Checked the vendor balances",
  "operator.update": "Changed an operator",
  "operator.bootstrap": "Added the first admin",
  "operator.first_super_admin": "Made the first super admin",
  "operator.scope": "Changed the customers of an operator",
  "operator.named_usage": "Changed who may see named use",
  "operator.breakglass": "Used the emergency key",
  "operator.key_limited": "Refused many wrong emergency keys",
  "operator.code_sent": "Sent a sign-in code",
  "operator.code_send_failed": "Could not send a sign-in code",
  "operator.code_limited": "Refused many sign-in codes",
  "operator.signin_refused": "Refused a sign-in",
  "operator.passkey_added": "Added a passkey",
  "operator.passkey_removed": "Removed a passkey",
  "operator.passkey_reset": "Reset the passkeys of an operator",
  "registry.resolve": "Looked up a customer's box",
  "router.failover": "A backup model answered",
  "router.unpriced_tier": "Served a tier with no price",
  "router.capability_missing": "A model could not do the job",
  "router.run_ceiling_tripped": "Stopped a run at its cost limit",
  "router.byok_unbilled": "Served on the customer's own key, not charged",
  "router.decide_unreadable": "Could not read a decision reply",
  "router.usage_unreadable": "Could not read the vendor's usage",
  "router.usage_partition_failed": "Could not split a call's usage",
  "router.unmeasured_quantity": "Served a call with no measured size",
};

const LIFECYCLE_WORDS: Record<string, string> = {
  active: "Made active",
  suspended: "Suspended",
  cancelled: "Cancelled",
  deleted: "Deleted",
};

/** A code in words, or the code itself when it is new. */
export function actionWords(code: string, detail?: unknown): string {
  // One code for four acts. A person looks for "Suspended", so say that.
  const to = code === "org.lifecycle" ? (detail as { to?: unknown } | null | undefined)?.to : null;
  if (typeof to === "string" && Object.hasOwn(LIFECYCLE_WORDS, to)) return LIFECYCLE_WORDS[to];
  // A second create of a customer who is there. It made nobody.
  if (code === "org.provision" && (detail as { changed?: unknown } | null | undefined)?.changed === false) {
    return "Sent a customer's create again, and nothing changed";
  }
  if (code === "operator.add" && (detail as { changed?: unknown } | null | undefined)?.changed === false) {
    return "Added an operator again, and nothing changed";
  }
  if (code === "operator.signin") {
    const method = (detail as { method?: unknown } | null | undefined)?.method;
    if (method === "passkey") return "Signed in with a passkey";
    if (method === "setup") return "Signed in with a code, and set up a passkey";
  }
  // With the flag of the role on, the first person of an empty list gets it.
  if (code === "operator.bootstrap" && (detail as { role?: unknown } | null | undefined)?.role === "super_admin") {
    return "Added the first super admin";
  }
  return ACTION_WORDS[code] ?? code;
}

const KEY_WORDS: Record<string, string> = {
  delta: "credits",
  price_paid_inr: "paid ₹",
  from: "from",
  to: "to",
  reason: "reason",
  plan_slug: "plan",
  seats: "seats",
  email: "person",
  member_email: "person",
  owner_email: "owner",
  ref: "reference",
  tier: "tier",
  task: "job",
  model: "model",
  provider: "vendor",
};

/** "name: value · name: value", from a detail object. Never a JSON blob. */
export function describeDetail(detail: unknown): string {
  if (detail === null || detail === undefined) return "";
  if (typeof detail !== "object") return String(detail);
  const parts: string[] = [];
  for (const [k, v] of Object.entries(detail as Record<string, unknown>)) {
    if (v === null || v === undefined || v === "") continue;
    const name = KEY_WORDS[k] ?? k.replace(/_/g, " ");
    const value =
      typeof v === "object" ? (Array.isArray(v) ? v.join(", ") : JSON.stringify(v)) : String(v);
    parts.push(`${name}: ${value.length > 80 ? `${value.slice(0, 77)}…` : value}`);
  }
  return parts.join(" · ");
}
