import { useState, type ReactNode } from "react";

import {
  Alert, AlertDescription, AlertTitle, Card, CardContent, CardDescription, CardHeader, CardTitle, Icon, Input, Label, Select, SelectContent, SelectItem,
  SelectTrigger, SelectValue, Textarea,
} from "@cc/ui/blocks";

import { LENGTHS, NOBODY, knownSites, type EditForm, type Person, type VisitRow } from "./data";
import { clashes, emailOf, hoursText, isoTime, lengthText, slotText, typedTime } from "./visiting";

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

const NONE = "none";
const OTHER = "other";

/**
 * The engineer box: nobody, a member that the app knows, or the work email of another member. The app cannot read the list
 * of members, so the page says it. A typed text goes out with each key, so a save never drops it: a whole email is an
 * engineer, and the rest is a name with no email, which `engineerProblem` of `data.ts` refuses.
 */
function EngineerPicker(props: { id: string; value: Person; choices: readonly Person[]; disabled: boolean; error?: string; onPick: (p: Person) => void }) {
  const { id, value, choices, disabled, error, onPick } = props;
  const [other, setOther] = useState(!value.email && !!value.name);
  const [typed, setTyped] = useState(value.email ? "" : value.name.trim());
  // An engineer that the list does not hold still shows, by name.
  const known = value.email && !choices.some((c) => c.email === value.email) ? [...choices, { email: value.email, name: value.name || value.email }] : choices;
  const type = (text: string) => {
    setTyped(text);
    const email = emailOf(text);
    onPick(email ? { email, name: choices.find((c) => c.email === email)?.name ?? email } : { email: "", name: text.trim() || " " });
  };
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <Select value={other ? OTHER : value.email || NONE} disabled={disabled}
        onValueChange={(v) => {
          setOther(v === OTHER);
          if (v === OTHER) type("");
          else onPick(known.find((c) => c.email === v) ?? NOBODY);
        }}>
        <SelectTrigger aria-label="Engineer"><SelectValue placeholder="Nobody yet" /></SelectTrigger>
        <SelectContent>
          <SelectItem value={NONE}>Nobody yet</SelectItem>
          {known.map((c) => <SelectItem key={c.email} value={c.email}>{c.name}</SelectItem>)}
          <SelectItem value={OTHER}>Another member...</SelectItem>
        </SelectContent>
      </Select>
      {other ? (
        <Field id={id} label="Work email of the engineer" error={error} hint="The app cannot check the list of members, so check the spelling.">
          <Input id={id} type="email" value={typed} placeholder="name@company.in" autoComplete="off" disabled={disabled} onChange={(e) => type(e.target.value)} {...errorProps(id, error)} />
        </Field>
      ) : null}
    </div>
  );
}

/** The plan of a visit: the day and the time, the length and the engineer, with the other visits of the engineer then. */
export function PlanFields(props: {
  id: string;
  when: string; minutes: number; engineer: Person;
  /** The id of a saved visit, so it never clashes with itself. */
  visit?: string;
  rows: readonly VisitRow[]; choices: readonly Person[]; today: string; now: number; disabled: boolean;
  whenError?: string; whenHint?: string; engineerError?: string;
  /** Why the check for two visits at one time can miss a visit, or "". */
  partial: string;
  onChange: (change: { when?: string; minutes?: number; engineer?: Person }) => void;
}) {
  const { id, when, minutes, engineer, rows, disabled, onChange } = props;
  const start = typedTime(when);
  const others = start === null ? [] : clashes(rows, { id: props.visit, engineer: engineer.email, startsAt: isoTime(start), minutes });
  const lengths = [...new Set([...LENGTHS, minutes])].sort((a, b) => a - b);
  const whenId = [id, "when"].join("-");
  return (
    <div className="flex flex-col gap-3">
      <div className="grid gap-3 @[32rem]:grid-cols-2">
        <Field id={whenId} label="Day and time" error={props.whenError} hint={start !== null && start < props.now ? "This time is past, so the visit shows as late." : props.whenHint}>
          <Input id={whenId} type="datetime-local" value={when} onChange={(e) => onChange({ when: e.target.value })} {...errorProps(whenId, props.whenError)} />
        </Field>
        <Field id={[id, "length"].join("-")} label="Length">
          <Select value={String(minutes)} disabled={disabled} onValueChange={(v) => onChange({ minutes: Number(v) })}>
            <SelectTrigger aria-label="Length"><SelectValue placeholder="Choose a length" /></SelectTrigger>
            <SelectContent>{lengths.map((m) => <SelectItem key={m} value={String(m)}>{lengthText(m)}</SelectItem>)}</SelectContent>
          </Select>
        </Field>
      </div>
      <Field id={[id, "engineer"].join("-")} label="Engineer">
        <EngineerPicker id={[id, "email"].join("-")} value={engineer} choices={props.choices} disabled={disabled} error={props.engineerError} onPick={(p) => onChange({ engineer: p })} />
      </Field>
      {others.length ? (
        <Alert icon="TriangleAlert" className="border-warning bg-warning/10">
          <div className="min-w-0">
            <AlertTitle className="break-words">{[engineer.name || engineer.email, "has another visit at this time"].join(" ")}</AlertTitle>
            <AlertDescription className="break-words">
              {[others.slice(0, 3).map((r) => [r.customer, slotText(r, props.today)].join(": ")).join(". "), others.length > 3 ? [". And", others.length - 3, "more"].join(" ") : "", ". You can still save it."].join("")}
            </AlertDescription>
          </div>
        </Alert>
      ) : null}
      {props.partial && engineer.email ? <p className="text-xs text-muted-foreground">{props.partial}</p> : null}
    </div>
  );
}

interface EditorProps {
  /** Why the check for two visits at one time can miss a visit, or "". */
  partial: string;
  form: EditForm;
  /** True for a new visit that copies a sample: the editor says what the copy took. */
  copied: boolean;
  /** The visits that the page knows: for the clashes and for the sites of earlier visits. */
  rows: readonly VisitRow[];
  choices: readonly Person[];
  today: string;
  now: number;
  /** The words of each problem, shown after the first try to save. */
  problems: Record<string, string>;
  /** True while a save waits. The fields are off then, because the save already holds the values that it writes. */
  busy: boolean;
  /** One change of the form. It gets the newest form. */
  onChange: (change: (form: EditForm) => EditForm) => void;
}

/** The editor of one visit: who, where, what to do there, and when for a new one. */
export function VisitEditor(props: EditorProps) {
  const { form, copied, problems, busy, onChange } = props;
  const isNew = !form.id;
  const set = (change: Partial<EditForm>) => onChange((f) => ({ ...f, ...change }));
  const sites = isNew ? knownSites(props.rows, form.customer).filter((s) => s.customer !== form.customer || s.address !== form.address) : [];
  const bind = (key: "customer" | "contact" | "phone" | "address" | "job" | "notes") => {
    const id = ["v", key].join("-");
    return { id, value: form[key], onChange: (e: { target: { value: string } }) => set({ [key]: e.target.value }), ...errorProps(id, problems[key]) };
  };
  return (
    <fieldset disabled={busy} className="@container m-0 flex min-w-0 flex-col gap-4 border-0 p-0">
      {copied || (isNew && form.follows) ? (
        <Alert icon="Info">
          <div className="flex flex-col gap-0.5">
            <AlertTitle>{copied ? "A new visit from a sample" : "The follow-up of a visit"}</AlertTitle>
            <AlertDescription>
              {copied ? "It takes the work and the length of the sample. Enter the real customer, the site and the time."
                : "The customer, the site, the contact, the engineer and the work are filled in. Agree on a time with the customer, then plan it."}
            </AlertDescription>
          </div>
        </Alert>
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle>The customer and the site</CardTitle>
          <CardDescription>The engineer sees this on the phone.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-3 @[44rem]:grid-cols-2">
          <div className="flex min-w-0 flex-col gap-2 @[44rem]:col-span-2">
            <Field id="v-customer" label="Customer" error={problems.customer} hint={isNew ? "Type two letters to find the site of an earlier visit." : undefined}>
              <Input {...bind("customer")} placeholder="Company or person" autoComplete="off" />
            </Field>
            {sites.length ? (
              <ul className="flex flex-col divide-y divide-border rounded-lg border border-border" aria-label="Sites of earlier visits">
                {sites.map((s) => (
                  <li key={[s.customer, s.address].join("|")}>
                    <button type="button" onClick={() => set(s)}
                      className="flex w-full items-start gap-2 px-3 py-2 text-left text-sm hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring">
                      <Icon name="MapPin" size={14} className="mt-0.5 shrink-0 text-muted-foreground" />
                      <span className="flex min-w-0 flex-col">
                        <span className="break-words text-foreground">{s.customer}</span>
                        <span className="break-words text-xs text-muted-foreground">{[s.address.replace(/\s*\n\s*/g, ", "), s.contact].filter(Boolean).join(" · ")}</span>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
          <div className="@[44rem]:col-span-2">
            <Field id="v-address" label="Site address" error={problems.address}><Textarea {...bind("address")} rows={2} placeholder="Plot 14, MIDC Phase 2, Chakan, Pune 410501" /></Field>
          </div>
          <Field id="v-contact" label="Contact at the site" error={problems.contact} hint="Optional. The person to ask for."><Input {...bind("contact")} placeholder="Farah Shaikh" autoComplete="off" /></Field>
          <Field id="v-phone" label="Phone of the contact" error={problems.phone} hint="Optional."><Input {...bind("phone")} type="tel" inputMode="tel" placeholder="+91 98000 10101" autoComplete="off" /></Field>
        </CardContent>
      </Card>

      <Card>
        <CardHeader><CardTitle>The work</CardTitle></CardHeader>
        <CardContent className="flex flex-col gap-3">
          <Field id="v-job" label="What to do there" error={problems.job}><Textarea {...bind("job")} rows={3} placeholder="The sealing machine stops after ten minutes. Check the heater." /></Field>
          <Field id="v-notes" label="Notes for the team" error={problems.notes} hint="Optional. The report for the customer never holds them."><Textarea {...bind("notes")} rows={2} placeholder="Ask for the gate pass at gate 2" /></Field>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>The plan</CardTitle>
          {isNew ? <CardDescription>You can choose the engineer later. A visit with no engineer waits under To plan.</CardDescription> : null}
        </CardHeader>
        <CardContent>
          {isNew ? (
            <PlanFields id="v" when={form.when} minutes={form.minutes} engineer={form.engineer} rows={props.rows} choices={props.choices} today={props.today} now={props.now} disabled={busy}
              whenError={problems.when} engineerError={problems.engineer} partial={props.partial} onChange={set} />
          ) : (
            <p className="text-sm text-muted-foreground">
              {[slotText({ startsAt: isoTime(typedTime(form.when) ?? 0), minutes: form.minutes }, props.today), form.engineer.name || form.engineer.email || "no engineer yet"].join(", ")}
              {". The page of the visit changes the time, the length and the engineer, so the history keeps the old plan."}
            </p>
          )}
        </CardContent>
      </Card>
    </fieldset>
  );
}

/** The hours and the length of a visit, for a row: "14:30 to 16:00, 1 h 30 min". */
export const hoursLine = (v: { startsAt: string; minutes: number }): string => [hoursText(v), lengthText(v.minutes)].join(", ");
