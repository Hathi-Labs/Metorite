"use client";

// "New customer". It posts to `/api/operator/provision`, and the Console is the
// authority on each refusal. `lib/provision.ts` reads the answer.
//
// The seats start a free trial at once, and a second create of one company
// makes no second one, so a retry is safe.

import { useRouter } from "next/navigation";
import { useState } from "react";

import { post, succeeded, type Answer } from "@/lib/answer";
import { brand, signInPlace } from "@/lib/brand";
import {
  alreadyThere,
  madeTitle,
  mintedKeyFrom,
  refusalWordsOf,
  tenantOutcomeFrom,
  type MintedKey,
  type TenantOutcome,
} from "@/lib/provision";
import { slugProblem, suggestSlug } from "@/lib/slug";
import s from "./customers.module.css";
import KeyOnce from "./KeyOnce";
import { Button } from "./ui/Button";
import { Dialog } from "./ui/Dialog";
import { Field } from "./ui/Form";
import { Notice, Pairs } from "./ui/Layout";

export default function NewCustomer(props: { defaultDeploymentLabel: string; bothPlanes?: boolean }) {
  const [open, setOpen] = useState(false);
  const router = useRouter();
  return (
    <>
      <Button kind="main" icon="add" end onClick={() => setOpen(true)}>
        Customer
      </Button>
      {open && (
        <NewCustomerDialog
          {...props}
          onClose={(made) => {
            setOpen(false);
            if (made) router.refresh();
          }}
        />
      )}
    </>
  );
}

function NewCustomerDialog({
  defaultDeploymentLabel,
  bothPlanes = false,
  onClose,
}: {
  defaultDeploymentLabel: string;
  /** SGN-8: the create makes the company in the app too. The server page reads
   *  the flag, because this file cannot. */
  bothPlanes?: boolean;
  onClose: (made: boolean) => void;
}) {
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [slugTouched, setSlugTouched] = useState(false);
  const [ownerEmail, setOwnerEmail] = useState("");
  // Named by the operator, and named by NOBODY else (D46.6 item 1): the
  // operator credential is cross-org and carries no deployment identity.
  const [deploymentLabel, setDeploymentLabel] = useState(defaultDeploymentLabel);
  const [gstin, setGstin] = useState("");
  const [billingState, setBillingState] = useState("");
  const [coreSeats, setCoreSeats] = useState("5");
  // Open from the start when the server has no default, because it is required.
  const [more, setMore] = useState(!defaultDeploymentLabel);
  const [done, setDone] = useState<Answer | null>(null);
  // 🔴 The key, minted BY the create and shown ONCE. A customer with no key
  // gets no AI at all, and one ran for weeks that way. Null is NORMAL when the
  // customer was there already.
  const [minted, setMinted] = useState<MintedKey | null>(null);

  // Advisory only: the Console checks the short ID again.
  const slugIssue = slug ? slugProblem(slug) : null;
  const seats = Number(coreSeats);
  const blocked = !name.trim()
    ? "Type the company"
    : !slug.trim() || slugIssue
      ? "Check the short ID"
      : !ownerEmail.trim()
        ? "Type the owner"
        : !Number.isInteger(seats) || seats < 1
          ? "Type the seats"
          : !deploymentLabel.trim()
            ? "Type the server"
            : null;

  async function create(): Promise<string | null> {
    const body: Record<string, unknown> = {
      slug: slug.trim(),
      name: name.trim(),
      owner_email: ownerEmail.trim(),
      deployment_label: deploymentLabel.trim(),
      core_seats: Number(coreSeats),
    };
    if (gstin.trim()) body.gstin = gstin.trim();
    if (billingState.trim()) body.billing_state = billingState.trim();
    const answer = await post("/api/operator/provision", body);
    if (answer.status === undefined) return "No answer. Look at the list before you try again.";
    if (!succeeded(answer)) return refusalWordsOf(answer.text);
    setMinted(mintedKeyFrom(answer.text));
    setDone(answer);
    return "stay";
  }

  if (done) {
    // Null when the answer says nothing about the app: the flag is off.
    const tenant = bothPlanes ? tenantOutcomeFrom(done.text) : null;
    return (
      <Dialog
        // A new dialog: it starts on its panel, so an Enter does nothing.
        key="made"
        title={madeTitle(done.text)}
        // The name of a repeat was typed here, and nothing saved it.
        target={alreadyThere(done.text) ? slug.trim() : name.trim()}
        dirty={minted !== null}
        closeLabel={minted ? "I saved it" : "Done"}
        onClose={() => onClose(true)}
      >
        {minted && <KeyOnce token={minted.token} />}
        <InTheApp tenant={tenant} />
        <Pairs
          items={[
            ["Owner", ownerEmail.trim()],
            // No invite goes out. The owner signs in with this address.
            ["Signs in at", brand().app_host ? `https://${brand().app_host}` : signInPlace()],
          ]}
        />
      </Dialog>
    );
  }

  return (
    <Dialog
      title="New customer"
      line="A free trial starts now."
      act={{ label: "Create", icon: "add", run: create, blocked }}
      onClose={() => onClose(false)}
    >
      <Field
        label="Company"
        value={name}
        hint={slug && !slugIssue ? <span className={s.slug}>{slug}</span> : undefined}
        onChange={(e) => {
          setName(e.target.value);
          // The short ID follows the name until the operator writes their own.
          if (!slugTouched) setSlug(suggestSlug(e.target.value));
        }}
      />
      <Field
        label="Owner email"
        type="email"
        value={ownerEmail}
        placeholder="name@company.com"
        onChange={(e) => setOwnerEmail(e.target.value)}
      />
      <Field label="Seats" type="number" min={1} value={coreSeats} onChange={(e) => setCoreSeats(e.target.value)} />
      <details
        className={s.more}
        open={more || slugIssue !== null}
        onToggle={(e) => setMore(e.currentTarget.open)}
      >
        <summary>More</summary>
        <div>
          <Field
            label="Short ID"
            value={slug}
            error={slugIssue}
            hint="It cannot change later."
            onChange={(e) => {
              setSlugTouched(true);
              setSlug(e.target.value);
            }}
          />
          <Field label="GSTIN" value={gstin} onChange={(e) => setGstin(e.target.value)} />
          <Field label="Billing state" value={billingState} onChange={(e) => setBillingState(e.target.value)} />
          <Field label="Server" value={deploymentLabel} onChange={(e) => setDeploymentLabel(e.target.value)} />
        </div>
      </details>
    </Dialog>
  );
}

/** Is the company in the app? Until it is, the owner cannot sign in.
 *
 * ⚠️ With the flag off this console does not know. A sweep on the server makes
 * the company after the create, and this app cannot read if it runs. So the
 * words name what the owner sees, and they promise no time. */
function InTheApp({ tenant }: { tenant: TenantOutcome | null }) {
  if (tenant === null) return <Notice tone="info">“No organization” at sign-in? Wait a minute.</Notice>;
  if (tenant.state === "made") return null;
  return (
    <Notice tone="warn">
      Not in the app yet. {tenant.reason ?? "The app gave no reason."}
      {tenant.state === "pending" && " Create it again to retry."}
    </Notice>
  );
}
