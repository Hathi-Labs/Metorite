import { useState } from "react";

import {
  Alert, AlertDescription, AlertTitle, Badge, Button, Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle, Label,
  Separator, Textarea,
} from "@cc/ui/blocks";

import { comparisonOf, formEstimate, itemTotal, rejectProblem, type QuoteForm, type RequestForm } from "./data";
import { plural, rupees } from "./editor";
import { dayText, neededText, paiseOf, statusOf } from "./purchase";

interface ViewProps {
  form: RequestForm;
  sample: boolean;
  today: string;
  /** The quote that the approver has chosen, by key. */
  choice: string | null;
  onChoose: (key: string) => void;
  /** The PO number that an approval gives now. */
  nextPo: string;
  /** True when the member raised this request. */
  mine: boolean;
  busy: boolean;
  /** False when the page has sent its changes. */
  canWrite: boolean;
  onApprove: () => void;
  onReject: (reason: string) => void;
  onReceived: () => void;
}

/** The page of one request: what and why, the items, the quotes side by side, and the decision. */
export function RequestView(props: ViewProps) {
  const { form, today } = props;
  const estimate = formEstimate(form);
  const status = statusOf(form.status);
  return (
    <div className="@container flex flex-col gap-4">
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <CardTitle>{form.title || "No title yet"}</CardTitle>
              <CardDescription className="mt-1">
                {[form.number, form.team, form.requestedBy ? `Requested by ${form.requestedBy}` : ""].filter(Boolean).join(" · ")}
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
              <dt className="text-xs text-muted-foreground">Needed by</dt>
              <dd className={form.neededBy && form.neededBy < today && (form.status === "submitted" || form.status === "approved" || form.status === "draft") ? "text-destructive" : "text-foreground"}>
                {!form.neededBy ? "-" : form.neededBy <= today ? neededText(form.neededBy, form.status, today) : dayText(form.neededBy)}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-muted-foreground">Estimate</dt>
              <dd className="tabular-nums text-foreground">{estimate ? rupees(estimate) : "-"}</dd>
            </div>
            <div>
              <dt className="text-xs text-muted-foreground">Sent for approval</dt>
              <dd className="text-foreground">{dayText(form.submittedOn) || "Not yet"}</dd>
            </div>
            <div>
              <dt className="text-xs text-muted-foreground">Quotes</dt>
              <dd className="text-foreground">{form.quotes.length ? plural(form.quotes.length, "vendor", "vendors") : "None yet"}</dd>
            </div>
          </dl>
          {form.reason ? (
            <div>
              <p className="text-xs text-muted-foreground">Why it is needed</p>
              <p className="whitespace-pre-line break-words text-sm text-foreground">{form.reason}</p>
            </div>
          ) : null}
        </CardContent>
      </Card>

      {/* The decision is off while a write waits for its card, because the card already holds the values that it writes. */}
      <fieldset disabled={props.busy} className="m-0 min-w-0 border-0 p-0">
        <Decision key={form.id ?? "new"} {...props} />
      </fieldset>

      <Card>
        <CardHeader>
          <CardTitle>Quotes side by side</CardTitle>
          <CardDescription>
            {form.quotes.length > 1
              ? "Each price includes GST. The lowest and the fastest come from the quotes that are still valid."
              : "Each price includes GST. Two or more quotes let the approver compare."}
          </CardDescription>
        </CardHeader>
        <CardContent>
          {form.quotes.length === 0 ? (
            <p className="rounded-lg border border-dashed border-border px-3 py-6 text-center text-sm text-muted-foreground">
              No vendor quote yet. Edit the request to add the prices that vendors gave you.
            </p>
          ) : (
            <Compare {...props} />
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Items</CardTitle>
          <CardDescription>The estimate of the requester, before any quote.</CardDescription>
        </CardHeader>
        <CardContent>
          {form.items.length === 0 ? (
            <p className="text-sm text-muted-foreground">No item yet.</p>
          ) : (
            <ul className="flex flex-col divide-y divide-border">
              {form.items.map((item) => (
                <li key={item.key} className="flex items-start justify-between gap-3 py-2">
                  <span className="flex min-w-0 flex-col">
                    <span className="break-words text-sm text-foreground">{item.item}</span>
                    <span className="text-xs text-muted-foreground">
                      {[`${item.quantity || "0"} ${item.unit || "nos"}`, item.price ? `${rupees(paiseOf(item.price) ?? 0)} each` : "", item.detail].filter(Boolean).join(" · ")}
                    </span>
                  </span>
                  <span className="shrink-0 text-sm tabular-nums text-foreground">{item.price ? rupees(itemTotal(item)) : "-"}</span>
                </li>
              ))}
              <li className="flex items-baseline justify-between gap-3 pt-3">
                <span className="text-sm font-medium text-foreground">Estimate</span>
                <span className="text-base font-semibold tabular-nums text-foreground">{estimate ? rupees(estimate) : "-"}</span>
              </li>
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

/** The quotes as cards side by side: one column on a phone, two or three on a wide page. */
function Compare({ form, today, choice, busy, onChoose }: ViewProps) {
  const compared = comparisonOf(form, today);
  const choosing = form.status === "submitted";
  return (
    <ul className="grid grid-cols-1 gap-3 @[40rem]:grid-cols-2 @[64rem]:grid-cols-3" aria-label="Vendor quotes">
      {form.quotes.map((q) => {
        const c = compared.get(q.key);
        const picked = choosing ? choice === q.key : q.chosen;
        return (
          <li key={q.key}
            className={["flex min-w-0 flex-col gap-3 rounded-xl border bg-card p-4", picked ? "border-primary ring-1 ring-primary" : "border-border"].join(" ")}>
            <div className="flex flex-col gap-1.5">
              <span className="break-words text-sm font-medium text-foreground">{q.vendor || "No vendor name"}</span>
              <span className="flex flex-wrap gap-1">
                {picked ? <Badge variant="success">{choosing ? "Your choice" : "Chosen"}</Badge> : null}
                {c?.lowest ? <Badge variant="secondary">Lowest price</Badge> : null}
                {c?.fastest ? <Badge variant="secondary">Fastest delivery</Badge> : null}
                {c?.expired ? <Badge variant="destructive">Price expired</Badge> : null}
              </span>
            </div>
            <div>
              <p className="text-2xl font-semibold tabular-nums text-foreground">{rupees(paiseOf(q.total) ?? 0)}</p>
              <p className="text-xs text-muted-foreground">
                {c && c.aboveLowest > 0 ? `${rupees(c.aboveLowest)} above the lowest` : form.quotes.length > 1 && c?.lowest ? "The lowest valid price" : "With GST"}
              </p>
            </div>
            <dl className="flex flex-col gap-1.5 text-sm">
              <QuoteFact label="Delivery" value={q.deliveryDays ? plural(Number(q.deliveryDays), "day", "days") : "-"} />
              <QuoteFact label="Payment" value={q.terms || "-"} />
              <QuoteFact label="Valid until" value={dayText(q.validUntil) || "-"} warn={c?.expired} />
              {q.contact ? <QuoteFact label="Contact" value={q.contact} /> : null}
            </dl>
            {q.note ? <p className="break-words text-xs text-muted-foreground">{q.note}</p> : null}
            {choosing ? (
              <Button className="mt-auto" variant={picked ? "primary" : "secondary"} size="sm" icon={picked ? "Check" : undefined}
                aria-pressed={picked} disabled={busy} onClick={() => onChoose(q.key)}>
                {picked ? "Chosen for approval" : "Choose this quote"}
              </Button>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}

function QuoteFact({ label, value, warn }: { label: string; value: string; warn?: boolean }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className={["min-w-0 break-words text-right", warn ? "text-destructive" : "text-foreground"].join(" ")}>{value}</dd>
    </div>
  );
}

/** The decision: the approval form while the request waits, and the record of the decision after it. */
function Decision(props: ViewProps) {
  const { form, choice, busy, canWrite } = props;
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  const [tried, setTried] = useState(false);
  const chosen: QuoteForm | undefined = form.quotes.find((q) => q.key === choice);

  if (form.status === "approved" || form.status === "received") {
    return (
      <Card role="region" aria-label="The decision">
        <CardHeader>
          <CardTitle>{form.status === "received" ? "Approved and received" : "Approved"}</CardTitle>
          <CardDescription>
            {[form.decidedBy ? `By ${form.decidedBy}` : "", form.decidedOn ? `on ${dayText(form.decidedOn)}` : ""].filter(Boolean).join(" ")}
          </CardDescription>
        </CardHeader>
        <CardContent>
          <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-sm @[48rem]:grid-cols-4">
            <div><dt className="text-xs text-muted-foreground">PO number</dt><dd className="font-medium text-foreground">{form.poNumber || "-"}</dd></div>
            <div><dt className="text-xs text-muted-foreground">Vendor</dt><dd className="break-words text-foreground">{form.vendor || "-"}</dd></div>
            <div><dt className="text-xs text-muted-foreground">Amount</dt><dd className="tabular-nums text-foreground">{form.amount ? rupees(form.amount) : "-"}</dd></div>
            <div><dt className="text-xs text-muted-foreground">Received</dt><dd className="text-foreground">{dayText(form.receivedOn) || "Not yet"}</dd></div>
          </dl>
        </CardContent>
        {form.status === "approved" ? (
          <CardFooter className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs text-muted-foreground">Send the PO number to the vendor. Mark the request received when the goods arrive.</p>
            <Button variant="secondary" size="sm" icon="PackageCheck" disabled={busy || !canWrite} onClick={props.onReceived}>Mark as received</Button>
          </CardFooter>
        ) : null}
      </Card>
    );
  }

  if (form.status === "rejected") {
    return (
      <Alert variant="destructive" icon="CircleX">
        <div className="min-w-0">
          <AlertTitle>Rejected{form.decidedBy ? ` by ${form.decidedBy}` : ""}{form.decidedOn ? ` on ${dayText(form.decidedOn)}` : ""}</AlertTitle>
          <AlertDescription>{form.rejectionReason || "No reason was given."} Edit the request to change it and send it again.</AlertDescription>
        </div>
      </Alert>
    );
  }

  if (form.status === "draft") {
    return (
      <Alert icon="FilePen">
        <div className="min-w-0">
          <AlertTitle>This request is a draft</AlertTitle>
          <AlertDescription>Nobody approves a draft. Edit it, add the vendor quotes, then send it for approval.</AlertDescription>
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
          {chosen
            ? `Approve ${chosen.vendor || "this vendor"} at ${rupees(paiseOf(chosen.total) ?? 0)}. The request gets PO number ${props.nextPo}.`
            : form.quotes.length
              ? "Choose a quote below, then approve it."
              : "A request needs a vendor quote before approval. Edit it to add one, or reject it with a reason."}
        </CardDescription>
      </CardHeader>
      {props.mine ? (
        <CardContent>
          <p className="text-xs text-muted-foreground">You raised this request. Many teams ask another person to approve it.</p>
        </CardContent>
      ) : null}
      {rejecting ? (
        <CardContent className="flex flex-col gap-1.5">
          <Label htmlFor="reject-reason">Why do you reject it?</Label>
          <Textarea id="reject-reason" rows={3} value={reason} placeholder="What the requester must change, or when to ask again"
            onChange={(e) => setReason(e.target.value)}
            {...(problem ? { "aria-invalid": true as const, "aria-describedby": "reject-reason-error" } : {})} />
          {problem ? <p id="reject-reason-error" className="text-xs text-destructive">{problem}</p> : null}
        </CardContent>
      ) : null}
      <Separator />
      <CardFooter className="flex flex-wrap justify-end gap-2 pt-4">
        {rejecting ? (
          <>
            <Button variant="ghost" size="sm" onClick={() => { setRejecting(false); setTried(false); }}>Cancel</Button>
            <Button variant="destructive" size="sm" icon="X" disabled={busy || !canWrite} loading={busy}
              onClick={() => { setTried(true); if (!rejectProblem(reason)) props.onReject(reason); }}>
              Reject the request
            </Button>
          </>
        ) : (
          <>
            <Button variant="secondary" size="sm" disabled={busy || !canWrite} onClick={() => setRejecting(true)}>Reject</Button>
            <Button variant="primary" size="sm" icon="Check" disabled={busy || !canWrite || !chosen} loading={busy} onClick={props.onApprove}>
              Approve and give the PO
            </Button>
          </>
        )}
      </CardFooter>
    </Card>
  );
}
