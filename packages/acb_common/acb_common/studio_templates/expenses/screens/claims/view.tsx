import { useState } from "react";

import {
  Alert, AlertDescription, AlertTitle, Badge, Button, Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle, FileView,
  Icon, Input, Label, Separator, Textarea,
} from "@cc/ui/blocks";
import type { StudioDataDoor } from "@cc/ui/blocks";

import { formTotal, lineAmount, paidProblems, rejectProblem, type ClaimForm } from "./data";
import { lineRupees, plural, rupees } from "./editor";
import { byCategory, categoryLabel, dayText, paiseOf, spanText, statusOf } from "./expense";

interface ViewProps {
  form: ClaimForm;
  sample: boolean;
  today: string;
  door: StudioDataDoor;
  /** Why the viewer may not decide this claim, or null when the viewer may. */
  block: string | null;
  busy: boolean;
  /** False when the page has sent its changes. */
  canWrite: boolean;
  onApprove: () => void;
  onReject: (reason: string) => void;
  onPaid: (paidOn: string, reference: string) => void;
}

/** The page of one claim: what it is for, the decision, the expenses and the receipts. */
export function ClaimView(props: ViewProps) {
  const { form, today } = props;
  const total = formTotal(form);
  const status = statusOf(form.status);
  const parts = byCategory(form.lines.map((l) => ({ category: l.category, amount: paiseOf(l.amount) })));
  return (
    <div className="@container flex flex-col gap-4">
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <CardTitle>{form.title || "No title yet"}</CardTitle>
              <CardDescription className="mt-1">
                {[form.number, form.claimant ? `Filed by ${form.claimant}` : "", form.team].filter(Boolean).join(" · ")}
              </CardDescription>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {props.sample ? <Badge variant="outline">Sample</Badge> : null}
              <Badge variant={status.badge}>{status.label}</Badge>
            </div>
          </div>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-sm @[48rem]:grid-cols-4">
            <div>
              <dt className="text-xs text-muted-foreground">Total</dt>
              <dd className="text-base font-semibold tabular-nums text-foreground">{rupees(total)}</dd>
            </div>
            <div>
              <dt className="text-xs text-muted-foreground">Expenses</dt>
              <dd className="text-foreground">{form.lines.length ? spanText(form.lines.map((l) => l.spentOn)) || plural(form.lines.length, "expense", "expenses") : "None yet"}</dd>
            </div>
            <div>
              <dt className="text-xs text-muted-foreground">Sent for approval</dt>
              <dd className="text-foreground">{dayText(form.submittedOn) || "Not yet"}</dd>
            </div>
            <div>
              <dt className="text-xs text-muted-foreground">Receipts</dt>
              <dd className={form.receipts.length || form.status === "draft" ? "text-foreground" : "text-destructive"}>
                {form.receipts.length ? plural(form.receipts.length, "file", "files") : "None attached"}
              </dd>
            </div>
          </dl>
          {form.note ? (
            <div>
              <p className="text-xs text-muted-foreground">Note to the approver</p>
              <p className="whitespace-pre-line break-words text-sm text-foreground">{form.note}</p>
            </div>
          ) : null}
        </CardContent>
      </Card>

      {/* The decision is off while a write waits for its card, because the card already holds the values that it writes. */}
      <fieldset disabled={props.busy} className="m-0 min-w-0 border-0 p-0">
        <Decision key={[form.id ?? "new", form.status].join(":")} {...props} />
      </fieldset>

      <Card>
        <CardHeader>
          <CardTitle>Expenses</CardTitle>
          <CardDescription>{parts.length ? parts.map((p) => [categoryLabel(p.category), rupees(p.amount)].join(" ")).join(" · ") : "Each bill of the claim."}</CardDescription>
        </CardHeader>
        <CardContent>
          {form.lines.length === 0 ? (
            <p className="text-sm text-muted-foreground">No expense yet.</p>
          ) : (
            <ul className="flex flex-col divide-y divide-border">
              {form.lines.map((line) => (
                <li key={line.key} className="flex items-start justify-between gap-3 py-2">
                  <span className="flex min-w-0 flex-col">
                    <span className="break-words text-sm text-foreground">{line.reason || "No reason given"}</span>
                    <span className="text-xs text-muted-foreground">{[dayText(line.spentOn), categoryLabel(line.category)].filter(Boolean).join(" · ")}</span>
                  </span>
                  <span className="shrink-0 text-sm tabular-nums text-foreground">{lineRupees(line)}</span>
                </li>
              ))}
              <li className="flex items-baseline justify-between gap-3 pt-3">
                <span className="text-sm font-medium text-foreground">Total</span>
                <span className="text-base font-semibold tabular-nums text-foreground">{rupees(form.lines.reduce((s, l) => s + lineAmount(l), 0))}</span>
              </li>
            </ul>
          )}
        </CardContent>
      </Card>

      <ReceiptsCard {...props} today={today} />
    </div>
  );
}

/** The receipts of a saved claim. Each one opens on a click, because each open reads the whole file. */
function ReceiptsCard({ form, door, sample }: ViewProps) {
  const [shown, setShown] = useState<string | null>(null);
  return (
    <Card>
      <CardHeader>
        <CardTitle>Receipts</CardTitle>
        <CardDescription>
          {sample
            ? "A sample holds no receipt file. A real claim shows each photo here, and each PDF with a Download button."
            : "Open a receipt to check it against the expenses. A PDF downloads."}
        </CardDescription>
      </CardHeader>
      <CardContent>
        {form.receipts.length === 0 ? (
          <p className="text-sm text-muted-foreground">No receipt is attached to this claim.</p>
        ) : (
          <ul className="flex flex-col gap-2" aria-label="Receipts of the claim">
            {form.receipts.map((r, i) => (
              <li key={r.key} className="flex min-w-0 flex-col gap-2 rounded-lg border border-border px-3 py-2">
                <div className="flex min-w-0 items-center gap-3">
                  <Icon name="Paperclip" size={16} className="shrink-0 text-muted-foreground" />
                  <span className="min-w-0 flex-1 truncate text-sm text-foreground">{r.name || `Receipt ${i + 1}`}</span>
                  {r.id && form.id ? (
                    <Button variant="ghost" size="sm" aria-expanded={shown === r.key} onClick={() => setShown(shown === r.key ? null : r.key)}>
                      {shown === r.key ? "Hide" : "Open"}
                    </Button>
                  ) : null}
                </div>
                {shown === r.key && r.id && form.id ? (
                  <FileView door={door} object="claim" record={form.id} field="receipts" value={{ id: r.id }} />
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

/** The decision: approve or reject while the claim waits, the payment while it waits for finance, and the record after. */
function Decision(props: ViewProps) {
  const { form, busy, canWrite, block, today } = props;
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const [tried, setTried] = useState(false);
  const [paidOn, setPaidOn] = useState(today);
  const [reference, setReference] = useState("");
  const by = [form.decidedBy ? `by ${form.decidedBy}` : "", form.decidedOn ? `on ${dayText(form.decidedOn)}` : ""].filter(Boolean).join(" ");
  const blocked = block ? (
    <CardContent>
      <p className="flex items-start gap-2 text-sm text-muted-foreground">
        <Icon name="Lock" size={14} className="mt-0.5 shrink-0" />
        <span>{block}</span>
      </p>
    </CardContent>
  ) : null;

  if (form.status === "paid") {
    return (
      <Card role="region" aria-label="The payment">
        <CardHeader>
          <CardTitle>Paid</CardTitle>
          <CardDescription>{["Approved", by].filter(Boolean).join(" ")}</CardDescription>
        </CardHeader>
        <CardContent>
          <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-sm @[48rem]:grid-cols-4">
            <div><dt className="text-xs text-muted-foreground">Paid on</dt><dd className="text-foreground">{dayText(form.paidOn) || "-"}</dd></div>
            <div><dt className="text-xs text-muted-foreground">Reference</dt><dd className="break-words text-foreground">{form.paymentRef || "-"}</dd></div>
            <div><dt className="text-xs text-muted-foreground">Amount</dt><dd className="tabular-nums text-foreground">{rupees(formTotal(form))}</dd></div>
            <div><dt className="text-xs text-muted-foreground">Marked by</dt><dd className="break-words text-foreground">{form.paidBy || "-"}</dd></div>
          </dl>
        </CardContent>
      </Card>
    );
  }

  if (form.status === "approved") {
    const problems = tried ? paidProblems(form, paidOn, reference, today) : {};
    return (
      <Card role="region" aria-label="Mark as paid">
        <CardHeader>
          <CardTitle>Approved, waiting for payment</CardTitle>
          <CardDescription>{[`Approved ${by}`.trim(), `Pay ${rupees(formTotal(form))} to ${form.claimant || "the person who filed it"}.`].join(". ")}</CardDescription>
        </CardHeader>
        {blocked ?? (
          <CardContent className="grid gap-3 @[40rem]:grid-cols-2">
            <div className="flex min-w-0 flex-col gap-1.5">
              <Label htmlFor="paid-on">Paid on</Label>
              <Input id="paid-on" type="date" max={today} value={paidOn} onChange={(e) => setPaidOn(e.target.value)}
                {...(problems.paidOn ? { "aria-invalid": true as const, "aria-describedby": "paid-on-error" } : {})} />
              {problems.paidOn ? <p id="paid-on-error" className="text-xs text-destructive">{problems.paidOn}</p> : null}
            </div>
            <div className="flex min-w-0 flex-col gap-1.5">
              <Label htmlFor="paid-ref">Payment reference</Label>
              <Input id="paid-ref" value={reference} placeholder="UTR or cheque number" autoComplete="off" onChange={(e) => setReference(e.target.value)}
                {...(problems.reference ? { "aria-invalid": true as const, "aria-describedby": "paid-ref-error" } : {})} />
              {problems.reference ? <p id="paid-ref-error" className="text-xs text-destructive">{problems.reference}</p> : null}
            </div>
          </CardContent>
        )}
        {block ? null : (
          <>
            <Separator />
            <CardFooter className="flex flex-wrap justify-end gap-2 pt-4">
              <Button variant="primary" size="sm" icon="Wallet" disabled={busy || !canWrite} loading={busy}
                onClick={() => { setTried(true); if (!Object.keys(paidProblems(form, paidOn, reference, today)).length) props.onPaid(paidOn, reference); }}>
                Mark as paid
              </Button>
            </CardFooter>
          </>
        )}
      </Card>
    );
  }

  if (form.status === "rejected") {
    return (
      <Alert variant="destructive" icon="CircleX">
        <div className="min-w-0">
          <AlertTitle>Rejected {by}</AlertTitle>
          <AlertDescription>{form.rejectionReason || "No reason was given."} The person who filed it can change it and send it again.</AlertDescription>
        </div>
      </Alert>
    );
  }

  if (form.status === "draft") {
    return (
      <Alert icon="FilePen">
        <div className="min-w-0">
          <AlertTitle>This claim is a draft</AlertTitle>
          <AlertDescription>{form.rejectionReason ? `It was rejected: ${form.rejectionReason.replace(/([^.!?])$/, "$1.")} ` : ""}Nobody approves a draft. Edit it, add the receipts, then send it for approval.</AlertDescription>
        </div>
      </Alert>
    );
  }

  const problem = tried ? rejectProblem(reason) : null;
  return (
    <Card role="region" aria-label="Approve or reject">
      <CardHeader>
        <CardTitle>Approve or reject</CardTitle>
        <CardDescription>
          {[`Approve ${rupees(formTotal(form))} for ${form.claimant || "the person who filed it"}.`,
            form.receipts.length ? "Open each receipt below to check it." : "No receipt is attached, so ask for one or reject the claim."].join(" ")}
        </CardDescription>
      </CardHeader>
      {blocked}
      {!block && rejecting ? (
        <CardContent className="flex flex-col gap-1.5">
          <Label htmlFor="reject-reason">Why do you reject it?</Label>
          <Textarea id="reject-reason" rows={3} value={reason} placeholder="What to change, or which receipt is missing"
            onChange={(e) => setReason(e.target.value)}
            {...(problem ? { "aria-invalid": true as const, "aria-describedby": "reject-reason-error" } : {})} />
          {problem ? <p id="reject-reason-error" className="text-xs text-destructive">{problem}</p> : null}
        </CardContent>
      ) : null}
      {block ? null : (
        <>
          <Separator />
          <CardFooter className="flex flex-wrap justify-end gap-2 pt-4">
            {rejecting ? (
              <>
                <Button variant="ghost" size="sm" onClick={() => { setRejecting(false); setTried(false); }}>Cancel</Button>
                <Button variant="destructive" size="sm" icon="X" disabled={busy || !canWrite} loading={busy}
                  onClick={() => { setTried(true); if (!rejectProblem(reason)) props.onReject(reason); }}>
                  Reject the claim
                </Button>
              </>
            ) : (
              <>
                <Button variant="secondary" size="sm" disabled={busy || !canWrite} onClick={() => setRejecting(true)}>Reject</Button>
                <Button variant="primary" size="sm" icon="Check" disabled={busy || !canWrite} loading={busy} onClick={props.onApprove}>Approve</Button>
              </>
            )}
          </CardFooter>
        </>
      )}
    </Card>
  );
}
