"use client";

// The acts on the whole customer. The head of its page holds the name, the paid
// plan, the acts that give access back, and the credits. `AccountDanger` is at
// the bottom of the page, and it holds the acts that take something away.
//
// The Console decides each one, and its refusal shows word for word. The rules
// are in `lib/lifecycle.ts` and `lib/customerForms.ts`.

import { useRouter } from "next/navigation";
import { useState } from "react";

import { post, refusalOf, succeeded } from "@/lib/answer";
import {
  ABSENT,
  ADMIN_CREDITS,
  asksAbsent,
  CREDIT_KINDS,
  creditsBlocked,
  creditsBody,
  ERASES,
  halfStarted,
  planBlocked,
  planBody,
  receiptText,
  type CreditForm,
  type CreditKind,
} from "@/lib/customerForms";
import { productName } from "@/lib/brand";
import { canActivate, formatPaise, TOMBSTONE_RE, type CatalogPlan } from "@/lib/format";
import { headActs, type HeadAct } from "@/lib/lifecycle";
import { refusedBy } from "@/lib/memberRemove";
import { formatInr, type Price } from "@/lib/money";
import { renameBlocked } from "@/lib/orgRename";
import { REASON_MAX, typedReason } from "@/lib/reason";
import { planLabel } from "@/lib/seatAssign";
import { send } from "@/lib/send";
import styles from "../../customers.module.css";
import { Acts, Button, IconButton } from "../../ui/Button";
import { Danger } from "../../ui/Danger";
import { Dialog } from "../../ui/Dialog";
import { Field, SelectField } from "../../ui/Form";
import { Notice } from "../../ui/Layout";

type Org = { slug: string; name: string; status: string; subscription: string | null };

export function HeadActs({
  org,
  plans,
  plansError,
  price,
  asked = null,
  canMove,
}: {
  org: Org;
  plans: CatalogPlan[];
  /** Why there is no plan to choose, or null. */
  plansError: string | null;
  /** The saved credit price, for the worth of a grant. */
  price: Price | null;
  /** The credits that the customer asked for, to start the form with. */
  asked?: number | null;
  /** This staff role may move the state of the account. */
  canMove: boolean;
}) {
  const [open, setOpen] = useState<HeadAct | "plan" | "credits" | null>(null);
  const router = useRouter();
  const close = () => setOpen(null);
  const shared = { org, onClose: close, onDone: () => router.refresh() };
  // A purged customer is a record for the books. A deleted one can still pay.
  const gone = TOMBSTONE_RE.test(org.slug);
  return (
    <>
      <Acts end>
        {!gone && canActivate(org.subscription) && (
          <IconButton framed icon="plan" label="Start a paid plan" onClick={() => setOpen("plan")} />
        )}
        {/* 🔴 Never an act that takes something away (task 7049). */}
        {headActs(org).filter((a) => canMove && !a.danger).map((a) => (
          <IconButton key={a.target} framed icon={a.icon} label={a.label} onClick={() => setOpen(a)} />
        ))}
      </Acts>
      {!gone && (
        <Button kind="main" icon="add" onClick={() => setOpen("credits")}>
          Credits
        </Button>
      )}
      {open === "plan" && <PlanDialog {...shared} plans={plans} plansError={plansError} />}
      {open === "credits" && <CreditsDialog {...shared} price={price} asked={asked} />}
      {typeof open === "object" && open !== null && <StateDialog {...shared} act={open} />}
    </>
  );
}

/** Suspend, cancel, mark deleted and purge: the last thing on the page. */
export function AccountDanger({ org, canMove }: { org: Org; canMove: boolean }) {
  const [open, setOpen] = useState<HeadAct | null>(null);
  const router = useRouter();
  const shared = { org, onClose: () => setOpen(null), onDone: () => router.refresh() };
  const rows = headActs(org)
    .filter((a) => canMove && a.danger)
    .map((a) => ({ name: a.label, label: a.label, line: [a.line, a.undo].filter(Boolean).join(" "), run: () => setOpen(a) }));
  return (
    <>
      <Danger rows={rows} />
      {open !== null && (open.target === "purge" ? <PurgeDialog {...shared} act={open} /> : <StateDialog {...shared} act={open} />)}
    </>
  );
}

type Shared = { org: Org; onClose: () => void; /** Read the page again, in place. */ onDone: () => void };

/** Rename on both planes: the app first, then the Console. The short ID never
 *  changes. `refusedBy` names which of the two refused. */
export function RenameAct({ slug, name }: { slug: string; name: string }) {
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState(name);
  const router = useRouter();
  return (
    <>
      <IconButton
        icon="edit"
        label="Rename"
        onClick={() => {
          setTyped(name);
          setOpen(true);
        }}
      />
      {open && (
        <Dialog
          title="Rename"
          target={slug}
          line="Their app shows the new name too."
          act={{
            label: "Rename",
            icon: "edit",
            blocked: renameBlocked(typed, name),
            run: async () => {
              const a = await post("/api/operator/orgs/rename", { org_slug: slug, name: typed });
              // One half can be done when the other half refuses. Read again.
              router.refresh();
              return succeeded(a) ? null : `${refusedBy(a.text)} refused: ${refusalOf(a)}`;
            },
          }}
          onClose={() => setOpen(false)}
        >
          <Field label="Name" value={typed} onChange={(e) => setTyped(e.target.value)} />
        </Dialog>
      )}
    </>
  );
}

/** Suspend, resume, end the trial, reinstate, cancel, mark deleted. */
function StateDialog({ org, act, onClose, onDone }: Shared & { act: HeadAct }) {
  const [reason, setReason] = useState("");
  return (
    <Dialog
      title={`${act.label}?`}
      target={org.name}
      line={act.line}
      typed={act.typed ? org.slug : undefined}
      act={{
        label: act.label,
        icon: act.icon,
        danger: act.danger,
        blocked: reason.trim() ? null : "Say why",
        run: async () => {
          const r = await send("/api/operator/lifecycle", "POST", {
            org_slug: org.slug,
            target: act.target,
            reason: reason.trim(),
          });
          if (!r.ok) return r.error;
          onDone();
          return null;
        },
      }}
      onClose={onClose}
    >
      <Field label="Reason" hint="The log keeps it." maxLength={REASON_MAX} value={reason} onChange={(e) => setReason(e.target.value)} />
    </Dialog>
  );
}

/**
 * Record a payment, and start the plan.
 *
 * 🔴 One act, and not two. The payment alone used to leave the account on trial,
 * and operators did not find the second button. So a start ends the trial too.
 */
function PlanDialog({
  org,
  plans,
  plansError,
  onClose,
  onDone,
}: Shared & { plans: CatalogPlan[]; plansError: string | null }) {
  const [form, setForm] = useState({ plan: plans[0]?.slug ?? "", seats: "5", credits: "", reference: "" });
  // A second press must not send a second start: only the trial is left to end.
  const [started, setStarted] = useState(false);
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) =>
    setForm((f) => ({ ...f, [k]: e.target.value }));

  async function start(): Promise<string | null> {
    if (!started) {
      const r = await send("/api/operator/activate", "POST", planBody(org.slug, form));
      if (!r.ok) return r.error;
      setStarted(true);
    }
    if (org.status === "trial") {
      const end = await send("/api/operator/lifecycle", "POST", {
        org_slug: org.slug,
        target: "active",
        reason: "paid plan started",
      });
      if (!end.ok) {
        onDone();
        return halfStarted(end.error);
      }
    }
    onDone();
    return null;
  }

  return (
    <Dialog
      title="Start a paid plan"
      target={org.name}
      line={org.status === "trial" ? "For a payment that arrived. It ends the trial." : "For a payment that arrived."}
      act={{ label: started ? "End trial" : "Start", icon: "plan", run: start, blocked: plansError ?? planBlocked(form) }}
      onClose={onClose}
    >
      {!started && (
        <>
          {plans.length > 0 && (
            <SelectField label="Plan" value={form.plan} onChange={set("plan")}>
              {plans.map((p) => (
                <option key={p.slug} value={p.slug}>
                  {planLabel(p, productName())}, {formatPaise(p.price_paise)} a seat
                </option>
              ))}
            </SelectField>
          )}
          <Field label="Seats" hint="Added to the seats they have" type="number" min={1} value={form.seats} onChange={set("seats")} />
          <Field label="Credits" hint="Optional" inputMode="decimal" value={form.credits} onChange={set("credits")} />
          <Field label="Payment reference" hint="Optional" value={form.reference} onChange={set("reference")} />
        </>
      )}
    </Dialog>
  );
}

function CreditsDialog({ org, price, asked, onClose, onDone }: Shared & { price: Price | null; asked: number | null }) {
  const [form, setForm] = useState<CreditForm>({ credits: asked === null ? "" : String(asked), kind: "", ref: "", paid: "" });
  const set = (k: keyof CreditForm) => (e: { target: { value: string } }) =>
    setForm((f) => ({ ...f, [k]: e.target.value }));
  const n = Number(form.credits);
  const worth = Number.isFinite(n) && n > 0 ? n : null;
  const paid = form.kind === "manual";
  return (
    <Dialog
      title="Add credits"
      target={org.name}
      act={{
        label: "Add",
        icon: "add",
        blocked: creditsBlocked(form),
        run: async () => {
          const r = await send("/api/operator/credits", "POST", creditsBody(org.slug, form));
          if (!r.ok) return r.error;
          onDone();
          return null;
        },
      }}
      onClose={onClose}
    >
      <Field
        label="Credits"
        inputMode="decimal"
        value={form.credits}
        hint={
          worth !== null && worth > ADMIN_CREDITS
            ? "Needs an admin"
            : !price
              ? "No credit price is saved"
              : worth !== null
                ? `Worth ${formatInr(worth * price.inrPerCredit)}`
                : undefined
        }
        onChange={set("credits")}
      />
      <SelectField
        label="Kind"
        value={form.kind}
        hint={CREDIT_KINDS.find((k) => k.key === form.kind)?.hint}
        onChange={(e) => setForm((f) => ({ ...f, kind: e.target.value as CreditKind }))}
      >
        <option value="">Choose</option>
        {CREDIT_KINDS.map((k) => (
          <option key={k.key} value={k.key}>
            {k.label}
          </option>
        ))}
      </SelectField>
      {paid && (
        <Field
          label="Paid, ₹"
          inputMode="decimal"
          value={form.paid}
          hint="Leave it empty if not known"
          onChange={set("paid")}
        />
      )}
      <Field
        label={paid ? "Bank reference" : "Reference"}
        value={form.ref}
        hint={paid ? "One reference adds credits once" : "Optional"}
        onChange={set("ref")}
      />
    </Dialog>
  );
}

/**
 * The purge: the one control here that destroys data. The short ID goes to the
 * server as `confirm`, and each door checks it again.
 *
 * The receipt SHOWS. It is the only record of what went, and a purge on the
 * wrong server is visible nowhere else.
 */
function PurgeDialog({ org, act, onClose }: Shared & { act: HeadAct }) {
  const router = useRouter();
  // The second question keeps the reason of the first one.
  const [reason, setReason] = useState("");
  const [absent, setAbsent] = useState(false);
  const [receipt, setReceipt] = useState<string | null>(null);

  async function purge(): Promise<string | null> {
    const a = await post("/api/operator/purge", {
      org_slug: org.slug,
      confirm: org.slug,
      ...typedReason(reason),
      ...(absent ? { accept_absent: true } : {}),
    });
    if (succeeded(a)) {
      setReceipt(receiptText(a.text));
      return "stay";
    }
    // 🔴 The app has no such company. An older purge took it, or this console
    // looks at the wrong server. In the second case a finish erases the record
    // of where the data is, so a person decides, with a second typed act.
    if (!absent && asksAbsent(a.text)) {
      setAbsent(true);
      return "stay";
    }
    return refusalOf(a);
  }

  if (receipt !== null) {
    return (
      <Dialog
        key="receipt"
        title="Purged"
        target={org.slug}
        line="Keep this receipt. It shows once."
        dirty
        closeLabel="I saved it"
        // The customer has a new short ID now, so this page is gone.
        onClose={() => router.push("/")}
      >
        <pre className={styles.receipt}>{receipt}</pre>
      </Dialog>
    );
  }
  // The second question is its own dialog, so its typed name starts empty.
  return (
    <>
      {!absent && (
        <Dialog
          title="Purge the data?"
          target={org.slug}
          line={act.line}
          typed={org.slug}
          act={{ label: "Purge", icon: "delete", danger: true, run: purge }}
          onClose={onClose}
        >
          <Field label="Reason" hint="Optional. The log keeps it." maxLength={REASON_MAX} value={reason} onChange={(e) => setReason(e.target.value)} />
        </Dialog>
      )}
      {absent && (
        <Dialog
          title="Finish the purge?"
          target={org.slug}
          line={ABSENT}
          typed={org.slug}
          act={{ label: "Finish", icon: "delete", danger: true, run: purge }}
          onClose={onClose}
        >
          <Notice tone="danger">{ERASES}</Notice>
        </Dialog>
      )}
    </>
  );
}
