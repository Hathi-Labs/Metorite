"use client";

import { useState } from "react";
import { slugProblem, suggestSlug } from "@/lib/slug";
import {
  alreadyThere,
  mintedKeyFrom,
  refusalWordsOf,
  tenantOutcomeFrom,
  type MintedKey,
} from "@/lib/provision";
import { brand, signInPlace } from "@/lib/brand";

// The "create a new customer" ACTION on the customers list. Create-only: it
// POSTs to the server-side `/api/operator/provision` BFF route, which holds the
// operator token — NOTHING here holds a credential. The Console is the authority
// on every refusal (400 missing deployment_label, 404 unknown label, 409 already
// placed elsewhere); this UI relays whatever it answers rather than pre-judging
// it. On success we show the operator what to tell the customer, then reload
// the list where the new org now appears (provision grants Core seats + a trial
// sub + placement, so it is immediately manageable via the detail page).

/** `ours`: the words are this page's own, not the body of an answer. */
type Result = { ok: boolean; text: string; ours?: true } | null;

// ⚠️ Must not THROW: submit() flips a busy flag around the await, and a
// rejected fetch would leave "Creating…" on screen forever with no message.
async function post(path: string, body: unknown): Promise<Result> {
  try {
    const res = await fetch(path, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
    });
    const text = await res.text();
    return { ok: res.ok, text };
  } catch {
    return {
      ok: false,
      ours: true,
      text: "no answer — the network dropped before the Console replied. Check the customer list before retrying: the create may or may not have landed.",
    };
  }
}

export default function NewCustomer({
  defaultDeploymentLabel,
  bothPlanes = false,
}: {
  defaultDeploymentLabel: string;
  /** SGN-8: the create makes the company in the app too. The server page reads
   *  the flag, because this file cannot. Off draws the panel of before. */
  bothPlanes?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [slug, setSlug] = useState("");
  const [slugTouched, setSlugTouched] = useState(false);
  const [name, setName] = useState("");
  const [ownerEmail, setOwnerEmail] = useState("");
  // Named by the operator, and named by NOBODY else (D46.6 item 1): the operator
  // credential is cross-org and carries no deployment identity, so the box has to
  // be said out loud. Editable free-text, prefilled from
  // OPERATOR_CONSOLE_DEFAULT_DEPLOYMENT_LABEL (the box's value is `gateway`); a
  // wrong label is handled by the Console's relayed 404, never inferred here.
  const [deploymentLabel, setDeploymentLabel] = useState(defaultDeploymentLabel);
  const [gstin, setGstin] = useState("");
  const [billingState, setBillingState] = useState("");
  const [coreSeats, setCoreSeats] = useState("5");
  const [result, setResult] = useState<Result>(null);
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);
  // 🔴 The organization key, minted BY the create and shown ONCE.
  //
  // A customer whose deployment holds no `cc_live_` key cannot be served by
  // the Router at all. `hathi-labs-llp` ran for weeks that way, because
  // minting was a separate act an operator had to remember. Provisioning now
  // does it, and this is the only moment the secret exists anywhere.
  //
  // ⚠️ Null is NORMAL on a re-create — that guard is what stops a retried
  // form issuing a pile of credentials. The panel is simply absent then.
  const [minted, setMinted] = useState<MintedKey | null>(null);

  function setNameAndMaybeSlug(v: string) {
    setName(v);
    // Autofill the slug from the company name until the operator edits it
    // themselves — advisory only, the Console stays the authority on validity.
    if (!slugTouched) setSlug(suggestSlug(v));
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    const body: Record<string, unknown> = {
      slug: slug.trim(),
      name: name.trim(),
      owner_email: ownerEmail.trim(),
      deployment_label: deploymentLabel.trim(),
      core_seats: Number(coreSeats),
    };
    if (gstin.trim()) body.gstin = gstin.trim();
    if (billingState.trim()) body.billing_state = billingState.trim();
    const r = await post("/api/operator/provision", body);
    setResult(r);
    setBusy(false);
    if (r?.ok) {
      setMinted(mintedKeyFrom(r.text));
      setDone(true);
    }
  }

  // Advisory only — the Console's `ProvisionRequest` validator is the fence.
  // Shown here so the operator fixes a bad slug before the round trip, rather
  // than reading a pydantic 422 out of the relayed error panel.
  const slugIssue = slugProblem(slug);

  const canSubmit =
    slug.trim().length > 0 &&
    slugIssue === null &&
    name.trim().length > 0 &&
    ownerEmail.trim().length > 0 &&
    deploymentLabel.trim().length > 0 &&
    Number.isInteger(Number(coreSeats)) &&
    Number(coreSeats) >= 1;

  if (!open) {
    return (
      <button type="button" className="primary-cta" onClick={() => setOpen(true)}>
        + New customer
      </button>
    );
  }

  if (done) {
    // SGN-8. Null when the answer says nothing about the app: the flag is off.
    const tenant = bothPlanes && result ? tenantOutcomeFrom(result.text) : null;
    const repeat = bothPlanes && result !== null && alreadyThere(result.text);
    return (
      <div className="panel success-panel">
        <h2 style={{ marginTop: 0 }}>
          {repeat ? "✓ This customer already exists" : "✓ Customer created"}
        </h2>
        {repeat ? (
          <p>
            <strong>{name.trim()}</strong> was on the billing registry before this
            create. Open the customer to see its plan and its seats.
          </p>
        ) : (
          <p>
            <strong>{name.trim()}</strong> is set up with {coreSeats} seat
            {Number(coreSeats) === 1 ? "" : "s"} on a free trial.
          </p>
        )}
        {tenant?.state === "made" && (
          <p>
            Their company is in the app, and <strong>{ownerEmail.trim()}</strong> is
            its owner.
          </p>
        )}
        {tenant && tenant.state !== "made" && (
          <div className="banner">
            <strong>Their company is not in the app yet.</strong>{" "}
            {tenant.reason ?? "The app gave no reason."}
            {tenant.state === "pending" && (
              <p>
                {ownerEmail.trim()} cannot sign in until it is. Create the same
                customer again to retry. A retry never makes a second one.
              </p>
            )}
          </div>
        )}
        {/* 🔴 The organization key, shown ONCE and never again.
            Placed ABOVE "what to tell them" on purpose: everything below is
            advice the operator can come back for, and this is the one thing on
            the screen that ceases to exist when they navigate away.
            The `banner danger` + `pre.token` pair is the SAME shape the key
            panel on the customer page uses — one look, one vocabulary. */}
        {minted && (
          <div className="banner danger">
            <strong>Copy this key now. It is shown once and never again.</strong>
            <p>
              This is the key their deployment presents to our AI Router. We
              store only a hash, so nobody — including us — can look it up
              later. If it is lost, revoke it on the customer page and mint
              another.
            </p>
            <pre className="token">{minted.token}</pre>
            <p className="muted">
              Put it on their box as <code>CUSTOMER_CONSOLE_ORG_KEY</code>.
            </p>
          </div>
        )}

        <p className="muted">
          {tenant && tenant.state !== "made"
            ? "What to tell them, when their company is in the app:"
            : "What to tell them:"}
        </p>
        <ul className="muted">
          <li>
            <strong>{ownerEmail.trim()}</strong> signs in at{" "}
            <strong>{brand().app_host ? `https://${brand().app_host}` : signInPlace()}</strong> with Google — no invite
            link needed.
          </li>
          <li>
            They can add their own people from Settings → Billing inside the
            app, up to their seat count.
          </li>
        </ul>
        <p className="muted">
          When they&apos;ve paid, open the customer and{" "}
          <strong>activate their plan</strong>.
        </p>
        {/* ⚠️ Says what to DO, not how long to wait, and the difference is the
            whole repair. This panel used to promise sign-in worked right away.
            It did not work at all: creating a customer writes the CONSOLE
            plane, and their workspace is built on the server afterwards by the
            deployment's bootstrap sweep. An earlier draft of this fix promised
            "about a minute" instead — also wrong, because the sweep is behind
            CONSOLE_BOOTSTRAP_ENABLED, this app cannot read a gateway flag
            (lib/console.ts: never to a tenant deployment), and the flag is off
            by default. So the honest thing is to name the symptom and the
            remedy, which are true in both positions. */}
        {!tenant && (
          <p className="muted">
            If they see <strong>“No organization is linked to this email”</strong>
            , their workspace is still being prepared on the server. Wait a minute
            and retry. If it persists, the deployment&apos;s bootstrap sweep is
            not running — see <code>CONSOLE_BOOTSTRAP_ENABLED</code>.
          </p>
        )}
        <button type="button" onClick={() => window.location.reload()}>
          Done
        </button>
      </div>
    );
  }

  return (
    <form className="panel form-panel" onSubmit={submit}>
      <h2 style={{ marginTop: 0 }}>New customer</h2>
      <p className="muted">
        {/* ⚠️ Says what this DOES, and promises nothing about when the owner
            can sign in. It used to say "The owner can sign in immediately",
            which was false: this writes the CONSOLE plane, and their workspace
            is built afterwards by the deployment's bootstrap sweep — which is
            behind CONSOLE_BOOTSTRAP_ENABLED, off by default, and unreadable
            from this app by construction. The success panel carries the symptom
            and the remedy; this paragraph must not undo it. */}
        {bothPlanes && deploymentLabel.trim() === defaultDeploymentLabel ? (
          <>
            Creates the company in the app and on the billing registry, with its
            owner and seats, and starts a free trial. Safe to retry — creating
            the same company twice converges on one.
          </>
        ) : (
          <>
            Creates the company with its owner and seats on the billing registry,
            and starts a free trial. Safe to retry — creating the same
            company twice converges on one.
          </>
        )}
      </p>

      <label htmlFor="nc-name">Company name</label>
      <input
        id="nc-name"
        value={name}
        autoFocus
        placeholder="Fracktal Works"
        onChange={(e) => setNameAndMaybeSlug(e.target.value)}
      />

      <label htmlFor="nc-slug">Short ID (slug)</label>
      <input
        id="nc-slug"
        value={slug}
        placeholder="fracktal-works"
        onChange={(e) => {
          setSlugTouched(true);
          setSlug(e.target.value);
        }}
      />
      {/* `.field-hint.warn` already means "what you are about to save will not
          work yet", which is exactly this state. A new `.err` class would be a
          second colour vocabulary for it (root `CLAUDE.md` §4). */}
      {slugIssue ? (
        <div className="field-hint warn">{slugIssue}</div>
      ) : (
        <div className="field-hint">
          Lowercase letters, numbers and hyphens. Used in URLs and reports —
          cannot be changed later.
        </div>
      )}

      <label htmlFor="nc-email">Owner&apos;s email</label>
      <input
        id="nc-email"
        type="email"
        value={ownerEmail}
        placeholder="admin@customer.com"
        onChange={(e) => setOwnerEmail(e.target.value)}
      />
      <div className="field-hint">
        The Google account your customer&apos;s admin will sign in with.
      </div>

      <label htmlFor="nc-seats">Seats</label>
      <input
        id="nc-seats"
        type="number"
        min={1}
        value={coreSeats}
        onChange={(e) => setCoreSeats(e.target.value)}
      />
      <div className="field-hint">
        How many people can use the app. You can change this later when they
        subscribe.
      </div>

      <details className="advanced">
        <summary>Billing &amp; advanced</summary>
        <label htmlFor="nc-gstin">GSTIN (optional)</label>
        <input
          id="nc-gstin"
          value={gstin}
          onChange={(e) => setGstin(e.target.value)}
        />
        <label htmlFor="nc-state">Billing state (optional)</label>
        <input
          id="nc-state"
          value={billingState}
          onChange={(e) => setBillingState(e.target.value)}
        />
        <label htmlFor="nc-depl">Deployment</label>
        <input
          id="nc-depl"
          value={deploymentLabel}
          onChange={(e) => setDeploymentLabel(e.target.value)}
        />
        <div className="field-hint">
          Which server this customer runs on. Leave the default unless you know
          otherwise.
        </div>
      </details>

      <div style={{ display: "flex", gap: 8 }}>
        <button type="submit" disabled={busy || !canSubmit}>
          {busy ? "Creating…" : "Create customer"}
        </button>
        <button
          type="button"
          className="secondary"
          disabled={busy}
          onClick={() => setOpen(false)}
        >
          Cancel
        </button>
      </div>
      {result && !result.ok && bothPlanes && (
        <div className="result err">
          Could not create the customer.
          {"\n"}
          {result.ours ? result.text : refusalWordsOf(result.text)}
        </div>
      )}
      {result && !result.ok && !bothPlanes && (
        <div className="result err">
          Could not create the customer. The Console said:
          {"\n"}
          {result.text}
        </div>
      )}
    </form>
  );
}
