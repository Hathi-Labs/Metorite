import { useEffect, useState } from "react";

import {
  Alert, AlertDescription, Button, Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle, Input, Label, Select,
  SelectContent, SelectItem, SelectTrigger, SelectValue, Textarea,
} from "@cc/ui/blocks";

import type { LeaveRow, PersonRow } from "./data";
import {
  DEFAULT_ALLOWANCE, KINDS, balanceOf, clashesWith, daysText, isDay, kindOf, requestProblems, workingDays, type LeaveKind,
} from "./leave";

export interface RequestDraft {
  person: string;
  kind: LeaveKind;
  startsOn: string;
  endsOn: string;
  reason: string;
}

/**
 * The form of a new leave request, in the page. It shows the working days, the balance after it and each clash
 * before it sends. A screen sits in a frame as tall as its content, so the form is a card at the top of the page,
 * never a dialog that could draw out of sight.
 */
export function RequestForm(props: {
  open: boolean;
  people: PersonRow[];
  leaves: LeaveRow[];
  today: string;
  sending: boolean;
  /** False when the page can send no more changes. */
  canWrite: boolean;
  initial?: Partial<RequestDraft>;
  onClose: () => void;
  onSend: (draft: RequestDraft) => void;
}) {
  const { open, people, leaves, today, sending, canWrite, onClose, onSend } = props;
  const blank = (): RequestDraft => ({ person: people[0]?.id ?? "", kind: "annual", startsOn: today, endsOn: today, reason: "", ...props.initial });
  const [draft, setDraft] = useState<RequestDraft>(blank);
  const [tried, setTried] = useState(false);
  useEffect(() => {
    if (open) {
      setDraft(blank());
      setTried(false);
    }
    // Only a new open starts a new form.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const set = <K extends keyof RequestDraft>(key: K, value: RequestDraft[K]) => setDraft((d) => ({ ...d, [key]: value }));
  const problems = requestProblems(draft, leaves);
  const days = isDay(draft.startsOn) && isDay(draft.endsOn) ? workingDays(draft.startsOn, draft.endsOn).length : 0;
  const person = people.find((p) => p.id === draft.person);
  const year = Number((isDay(draft.startsOn) ? draft.startsOn : today).slice(0, 4));
  const balance = person ? balanceOf(person, leaves, year, today) : null;
  const counts = kindOf(draft.kind).counts;
  const clashes = draft.person && days
    ? clashesWith({ id: "new", person: draft.person, kind: draft.kind, startsOn: draft.startsOn, endsOn: draft.endsOn, status: "requested" }, leaves, people)
    : [];
  const name = (id: string) => people.find((p) => p.id === id)?.name ?? "Someone";

  const send = () => {
    setTried(true);
    if (problems.length === 0) onSend(draft);
  };

  if (!open) return null;
  return (
    <Card role="region" aria-label="Request leave" className="@container">
      <CardHeader>
        <CardTitle>Request leave</CardTitle>
        <CardDescription>The request waits for a decision on the Requests page. Nothing is booked until it is approved.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {/* The end of the write closes this form, so a text that is typed then is lost. */}
        <fieldset disabled={sending} className="m-0 min-w-0 border-0 p-0">
        <div className="grid gap-3 @[36rem]:grid-cols-2">
          <div className="flex flex-col gap-1.5 @[36rem]:col-span-2">
            <Label htmlFor="r-person">Person</Label>
            <Select value={draft.person} onValueChange={(v) => set("person", v)}>
              <SelectTrigger aria-label="Person"><SelectValue placeholder="Choose the person" /></SelectTrigger>
              <SelectContent>
                {people.map((p) => <SelectItem key={p.id} value={p.id}>{p.team ? `${p.name} (${p.team})` : p.name}</SelectItem>)}
              </SelectContent>
            </Select>
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="r-start">First day</Label>
            <Input id="r-start" type="date" value={draft.startsOn}
              onChange={(e) => { const v = e.target.value; setDraft((d) => ({ ...d, startsOn: v, endsOn: d.endsOn < v ? v : d.endsOn })); }} />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="r-end">Last day</Label>
            <Input id="r-end" type="date" value={draft.endsOn} min={draft.startsOn} onChange={(e) => set("endsOn", e.target.value)} />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="r-kind">Type</Label>
            <Select value={draft.kind} onValueChange={(v) => set("kind", v as LeaveKind)}>
              <SelectTrigger aria-label="Type"><SelectValue /></SelectTrigger>
              <SelectContent>
                {KINDS.map((k) => <SelectItem key={k.id} value={k.id}>{k.label}{k.counts ? "" : " (does not use the allowance)"}</SelectItem>)}
              </SelectContent>
            </Select>
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="r-reason">Reason (optional)</Label>
            <Input id="r-reason" value={draft.reason} placeholder="A family function, a trip, a doctor's visit"
              onChange={(e) => set("reason", e.target.value)} />
          </div>
        </div>
        </fieldset>

        <div role="status" className="flex flex-col gap-2 rounded-lg border border-border bg-muted/40 p-3 text-sm">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <span className="font-medium text-foreground">{days ? daysText(days) : "No working day yet"}</span>
            {balance && counts ? (
              <span className={balance.left - balance.waiting - days < 0 ? "text-xs text-destructive" : "text-xs text-muted-foreground"}>
                {name(draft.person)} has {balance.left} of {balance.allowance} days left in {year}
                {balance.waiting ? `, ${balance.waiting} waiting` : ""}. After this: {balance.left - balance.waiting - days}.
              </span>
            ) : balance ? (
              <span className="text-xs text-muted-foreground">{kindOf(draft.kind).label} does not use the allowance.</span>
            ) : null}
          </div>
          {clashes.length ? (
            <p className="text-xs text-destructive">
              Clash in the team: {clashes.map((c) => `${name(c.person)} is away on ${daysText(c.days)} of these`).join(", ")}.
            </p>
          ) : null}
        </div>

        {tried && problems.length ? (
          <Alert variant="destructive" icon="TriangleAlert">
            <AlertDescription>{problems.join(" ")}</AlertDescription>
          </Alert>
        ) : null}
      </CardContent>
      <CardFooter className="flex justify-end gap-2">
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button variant="primary" icon="Send" loading={sending} disabled={!canWrite} onClick={send}>Send request</Button>
      </CardFooter>
    </Card>
  );
}

export interface PersonDraft {
  name: string;
  team: string;
  email: string;
  allowance: string;
}

/** The form of a person, in the page: a new one, or the one that `person` names. */
export function PersonForm(props: {
  open: boolean;
  person: PersonRow | null;
  teams: string[];
  saving: boolean;
  /** False when the page can send no more changes. */
  canWrite: boolean;
  onClose: () => void;
  onSave: (draft: PersonDraft) => void;
}) {
  const { open, person, teams, saving, canWrite, onClose, onSave } = props;
  const blank = (): PersonDraft => ({
    name: person?.name ?? "", team: person?.team ?? "", email: person?.email ?? "",
    allowance: String(person?.allowance ?? (person ? "" : DEFAULT_ALLOWANCE)),
  });
  const [draft, setDraft] = useState<PersonDraft>(blank);
  const [tried, setTried] = useState(false);
  useEffect(() => {
    if (open) {
      setDraft(blank());
      setTried(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, person]);
  const set = (key: keyof PersonDraft, value: string) => setDraft((d) => ({ ...d, [key]: value }));
  const allowance = Number(draft.allowance);
  const errors: Record<string, string> = {};
  if (!draft.name.trim()) errors.name = "Enter the name.";
  if (draft.email.trim() && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(draft.email.trim())) errors.email = "Enter an email such as name@company.in.";
  if (draft.allowance.trim() && !(Number.isFinite(allowance) && allowance >= 0 && allowance <= 365)) errors.allowance = "Enter 0 to 365 days.";
  const show = (key: string) => (tried ? errors[key] : undefined);
  const invalid = (key: string) => (show(key) ? { "aria-invalid": true as const, "aria-describedby": `p-${key}-error` } : {});

  if (!open) return null;
  return (
    <Card role="region" aria-label={person ? `Edit ${person.name}` : "Add a person"} className="@container">
      <CardHeader>
        <CardTitle>{person ? `Edit ${person.name}` : "Add a person"}</CardTitle>
        <CardDescription>People of one team who are away on the same day show as a clash.</CardDescription>
      </CardHeader>
      <CardContent>
        {/* The end of the write closes this form, so a text that is typed then is lost. */}
        <fieldset disabled={saving} className="m-0 min-w-0 border-0 p-0">
        <div className="grid gap-3 @[36rem]:grid-cols-2">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="p-name">Name</Label>
            <Input id="p-name" value={draft.name} placeholder="Asha Nair" onChange={(e) => set("name", e.target.value)} {...invalid("name")} />
            {show("name") ? <p id="p-name-error" className="text-xs text-destructive">{show("name")}</p> : null}
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="p-team">Team</Label>
            <Input id="p-team" value={draft.team} placeholder="Support" list="p-teams" onChange={(e) => set("team", e.target.value)} />
            <datalist id="p-teams">{teams.map((t) => <option key={t} value={t} />)}</datalist>
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="p-email">Email (optional)</Label>
            <Input id="p-email" type="email" value={draft.email} placeholder="name@company.in" onChange={(e) => set("email", e.target.value)} {...invalid("email")} />
            {show("email") ? <p id="p-email-error" className="text-xs text-destructive">{show("email")}</p> : null}
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="p-allowance">Leave days a year</Label>
            <Input id="p-allowance" inputMode="numeric" value={draft.allowance} onChange={(e) => set("allowance", e.target.value)} {...invalid("allowance")} />
            {show("allowance") ? (
              <p id="p-allowance-error" className="text-xs text-destructive">{show("allowance")}</p>
            ) : (
              <p className="text-xs text-muted-foreground">Annual and casual leave use these days. Sick and unpaid leave do not.</p>
            )}
          </div>
        </div>
        </fieldset>
      </CardContent>
      <CardFooter className="flex justify-end gap-2">
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button variant="primary" loading={saving} disabled={!canWrite} onClick={() => { setTried(true); if (!Object.keys(errors).length) onSave(draft); }}>
          {person ? "Save changes" : "Add person"}
        </Button>
      </CardFooter>
    </Card>
  );
}
