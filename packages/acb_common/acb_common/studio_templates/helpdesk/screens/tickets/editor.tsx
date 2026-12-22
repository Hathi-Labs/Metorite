import { useState, type ReactNode } from "react";

import {
  Alert, AlertDescription, AlertTitle, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Input, Label, Select,
  SelectContent, SelectItem, SelectTrigger, SelectValue, Textarea,
} from "@cc/ui/blocks";

import { type Person, type TicketForm } from "./data";
import { CHANNELS, PRIORITIES, emailOf, isoOfLocal, localInput, type Channel, type Priority } from "./desk";

export const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

/** One labelled field with its error under it, linked for a screen reader. */
export function Field(props: { id: string; label: string; error?: string; children: ReactNode; hint?: string }) {
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <Label htmlFor={props.id}>{props.label}</Label>
      {props.children}
      {props.error ? (
        <p id={[props.id, "error"].join("-")} className="text-xs text-destructive">{props.error}</p>
      ) : props.hint ? (
        <p className="text-xs text-muted-foreground">{props.hint}</p>
      ) : null}
    </div>
  );
}

export const errorProps = (id: string, error?: string) =>
  error ? { "aria-invalid": true as const, "aria-describedby": [id, "error"].join("-") } : {};

const NOBODY = "none";
const OTHER = "other";

/** The words under the box for another member: the app cannot read the list of members. */
export const OTHER_MEMBER_HINT = "Type the work email of a member of this workspace. The app cannot check the list of members, so check the spelling.";

/**
 * The owner box: nobody, a member that the app knows, or the email of another member. `onPick` gets the member, or
 * null for nobody. The box of another member asks for a whole email before it calls `onPick`.
 */
export function OwnerPicker(props: {
  id: string; value: string; valueName: string; choices: readonly Person[]; disabled?: boolean; onPick: (p: Person | null) => void; pickLabel?: string;
}) {
  const { id, value, valueName, choices, disabled, onPick } = props;
  const [other, setOther] = useState(false);
  const [typed, setTyped] = useState("");
  const [tried, setTried] = useState(false);
  // An owner that the list does not hold still shows, by name.
  const known = value && !choices.some((c) => c.email === value) ? [...choices, { email: value, name: valueName || value }] : choices;
  const problem = tried && !emailOf(typed) ? "Enter a whole email, such as name@company.in." : undefined;
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <Select value={other ? OTHER : value || NOBODY} disabled={disabled}
        onValueChange={(v) => {
          if (v === OTHER) { setOther(true); setTried(false); return; }
          setOther(false);
          onPick(v === NOBODY ? null : known.find((c) => c.email === v) ?? null);
        }}>
        <SelectTrigger aria-label="Owner"><SelectValue placeholder="Nobody yet" /></SelectTrigger>
        <SelectContent>
          <SelectItem value={NOBODY}>Nobody yet</SelectItem>
          {known.map((c) => <SelectItem key={c.email} value={c.email}>{c.name}</SelectItem>)}
          <SelectItem value={OTHER}>Another member...</SelectItem>
        </SelectContent>
      </Select>
      {other ? (
        <div className="flex min-w-0 flex-col gap-1.5">
          <Label htmlFor={id}>Email of the member</Label>
          <div className="flex min-w-0 gap-2">
            <Input id={id} type="email" value={typed} placeholder="name@company.in" autoComplete="off" disabled={disabled}
              onChange={(e) => setTyped(e.target.value)} {...errorProps(id, problem)} />
            <Button variant="secondary" size="sm" disabled={disabled}
              onClick={() => {
                setTried(true);
                const email = emailOf(typed);
                if (!email) return;
                setOther(false);
                setTyped("");
                setTried(false);
                onPick({ email, name: email });
              }}>
              {props.pickLabel ?? "Use this email"}
            </Button>
          </div>
          {problem ? <p id={[id, "error"].join("-")} className="text-xs text-destructive">{problem}</p> : <p className="text-xs text-muted-foreground">{OTHER_MEMBER_HINT}</p>}
        </div>
      ) : null}
    </div>
  );
}

/**
 * The box of a due time. It keeps the text of the box, because the box gives no value while a person types a part
 * of it, and the form keeps the ISO time.
 */
function DueInput(props: { id: string; value: string; onChange: (iso: string) => void }) {
  const [text, setText] = useState(() => localInput(props.value));
  return (
    <Input id={props.id} type="datetime-local" value={text}
      onChange={(e) => { setText(e.target.value); props.onChange(isoOfLocal(e.target.value)); }} />
  );
}

interface EditorProps {
  form: TicketForm;
  /** True for a new ticket that copies a sample: the editor says what the copy took. */
  copied: boolean;
  /** The words of each problem, shown after the first try to save. */
  problems: Record<string, string>;
  choices: readonly Person[];
  /** True while a save waits. The fields are off then, because the save already holds the values that it writes. */
  busy: boolean;
  /** One change of the form. It gets the newest form. */
  onChange: (change: (form: TicketForm) => TicketForm) => void;
}

/** The editor of one ticket: who asked, on which channel, what about, how pressing, and by when. */
export function TicketEditor({ form, copied, problems, choices, busy, onChange }: EditorProps) {
  const set = <K extends keyof TicketForm>(key: K, value: TicketForm[K]) => onChange((f) => ({ ...f, [key]: value }));
  const isNew = !form.id;
  return (
    <fieldset disabled={busy} className="@container m-0 flex min-w-0 flex-col gap-4 border-0 p-0">
      {copied ? (
        <Alert icon="Info">
          <div className="flex flex-col gap-0.5">
            <AlertTitle>A new ticket from a sample</AlertTitle>
            <AlertDescription>
              It takes the subject, the channel and the priority of the sample, in your name. It takes no customer, no contact and no
              reply of the sample, because those are made up. Enter the real customer, then log the ticket.
            </AlertDescription>
          </div>
        </Alert>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle>Who asked</CardTitle>
          <CardDescription>The customer and how to reach them. The app sends no mail, so the team writes to this contact from its own mail or WhatsApp.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-3 @[44rem]:grid-cols-2">
          <Field id="t-customer" label="Customer" error={problems.customer}>
            <Input id="t-customer" value={form.customer} placeholder="Company or person" autoComplete="off"
              onChange={(e) => set("customer", e.target.value)} {...errorProps("t-customer", problems.customer)} />
          </Field>
          <Field id="t-contact" label="Contact email" error={problems.contactEmail} hint="Optional.">
            <Input id="t-contact" type="email" value={form.contactEmail} placeholder="name@company.in" autoComplete="off"
              onChange={(e) => set("contactEmail", e.target.value)} {...errorProps("t-contact", problems.contactEmail)} />
          </Field>
          <Field id="t-channel" label="Channel" error={problems.channel}>
            <Select value={form.channel} onValueChange={(v) => set("channel", v as Channel)}>
              <SelectTrigger aria-label="Channel"><SelectValue placeholder="Choose" /></SelectTrigger>
              <SelectContent>
                {CHANNELS.map((c) => <SelectItem key={c.id} value={c.id}>{c.label}</SelectItem>)}
              </SelectContent>
            </Select>
          </Field>
          <Field id="t-number" label="Ticket number" error={problems.number}>
            <Input id="t-number" value={form.number} autoComplete="off" onChange={(e) => set("number", e.target.value)} {...errorProps("t-number", problems.number)} />
          </Field>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>What it is about</CardTitle>
          <CardDescription>The subject shows in the queue. Copy the words of the customer below, so the team reads them first.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-3 @[44rem]:grid-cols-2">
          <div className="@[44rem]:col-span-2">
            <Field id="t-subject" label="Subject" error={problems.subject}>
              <Input id="t-subject" value={form.subject} placeholder="Invoice shows the wrong GST number" autoComplete="off"
                onChange={(e) => set("subject", e.target.value)} {...errorProps("t-subject", problems.subject)} />
            </Field>
          </div>
          <div className="@[44rem]:col-span-2">
            <Field id="t-description" label="What the customer asked" error={problems.description} hint="Optional. Later messages go on the ticket page.">
              <Textarea id="t-description" rows={4} value={form.description} onChange={(e) => set("description", e.target.value)}
                {...errorProps("t-description", problems.description)} />
            </Field>
          </div>
          <Field id="t-priority" label="Priority">
            <Select value={form.priority} onValueChange={(v) => set("priority", v as Priority)}>
              <SelectTrigger aria-label="Priority"><SelectValue /></SelectTrigger>
              <SelectContent>
                {PRIORITIES.map((p) => <SelectItem key={p.id} value={p.id}>{p.label}</SelectItem>)}
              </SelectContent>
            </Select>
          </Field>
          <Field id="t-due" label="Due" hint="The time by which the customer gets an answer. Leave it empty for no due time.">
            <DueInput id="t-due" value={form.due} onChange={(iso) => set("due", iso)} />
          </Field>
          {isNew ? (
            <div className="@[44rem]:col-span-2">
              <Field id="t-owner" label="Owner">
                <OwnerPicker id="t-owner-email" value={form.owner} valueName={form.ownerName} choices={choices}
                  onPick={(p) => onChange((f) => ({ ...f, owner: p?.email ?? "", ownerName: p?.name ?? "" }))} />
              </Field>
            </div>
          ) : (
            <p className="text-xs text-muted-foreground @[44rem]:col-span-2">Change the owner and the status on the ticket page. Each one saves in one step.</p>
          )}
        </CardContent>
      </Card>
    </fieldset>
  );
}
