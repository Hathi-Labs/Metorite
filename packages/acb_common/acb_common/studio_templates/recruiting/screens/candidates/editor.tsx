import { useState, type ReactNode } from "react";

import {
  Button, Card, CardContent, CardDescription, CardHeader, CardTitle, Icon, Input, Label, Select, SelectContent, SelectItem, SelectTrigger,
  SelectValue,
} from "@cc/ui/blocks";
import type { StudioDataDoor } from "@cc/ui/blocks";

import { MAX_FILES, OWNER_EMAIL_PROBLEM, openingName, type CandidateForm, type FileItem, type OpeningForm, type OpeningRow, type Person } from "./data";
import { OPENING_STATUSES, SOURCES, emailOf, type OpeningStatus, type Source } from "./hiring";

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
 * null for nobody. The box of another member asks for a whole email before it calls `onPick`. `typed` is the text of
 * that box, or undefined when it is closed. The parent holds it, so a save or a leave never drops it with no words.
 */
export function OwnerPicker(props: {
  id: string; value: string; valueName: string; choices: readonly Person[]; disabled?: boolean; onPick: (p: Person | null) => void; pickLabel?: string;
  typed: string | undefined; onTyped: (text: string | undefined) => void; error?: string;
}) {
  const { id, value, valueName, choices, disabled, onPick, typed, onTyped } = props;
  const other = typed !== undefined;
  const [tried, setTried] = useState(false);
  // An owner that the list does not hold still shows, by name.
  const known = value && !choices.some((c) => c.email === value) ? [...choices, { email: value, name: valueName || value }] : choices;
  const problem = props.error ?? (tried && !emailOf(typed ?? "") ? OWNER_EMAIL_PROBLEM : undefined);
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <Select value={other ? OTHER : value || NOBODY} disabled={disabled}
        onValueChange={(v) => {
          if (v === OTHER) { onTyped(typed ?? ""); setTried(false); return; }
          onTyped(undefined);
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
          <div className="flex min-w-0 flex-wrap gap-2">
            <Input id={id} type="email" className="min-w-0 flex-1 basis-40" value={typed} placeholder="name@company.in" autoComplete="off" disabled={disabled}
              onChange={(e) => onTyped(e.target.value)} {...errorProps(id, problem)} />
            <Button variant="secondary" size="sm" className="shrink-0" disabled={disabled}
              onClick={() => {
                setTried(true);
                const email = emailOf(typed ?? "");
                if (!email) return;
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

/** The words of a page that cannot take a file: the door has no picker. */
const NO_FILES_HERE = "This page cannot attach a file here. File uploads are off for this workspace, or this is a test view of the app.";

/** The file pick of the screen. The screen owns it, so a late file reaches only the record that was open at the click. */
export interface Pick {
  door: StudioDataDoor;
  picking: boolean;
  pickError: string | null;
  onPick: () => void;
  onSkipPick: () => void;
}

/** The files of an editor: each file of the record, and a button that asks the page to pick one more. */
function FilesEditor(props: Pick & { title: string; hint: string; add: string; empty: string; files: readonly FileItem[]; onRemove: (key: string) => void }) {
  const { door, picking, pickError, files } = props;
  const full = files.length >= MAX_FILES;
  return (
    <Card>
      <CardHeader>
        <CardTitle>{props.title}</CardTitle>
        <CardDescription>{props.hint}</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {files.length === 0 ? (
          <p className="rounded-lg border border-dashed border-border px-3 py-4 text-center text-sm text-muted-foreground">{props.empty}</p>
        ) : (
          <ul className="flex flex-col gap-2" aria-label={props.title}>
            {files.map((f, i) => (
              <li key={f.key} className="flex min-w-0 items-center gap-3 rounded-lg border border-border px-3 py-2">
                <Icon name="Paperclip" size={16} className="shrink-0 text-muted-foreground" />
                <span className="flex min-w-0 flex-1 flex-col">
                  <span className="truncate text-sm text-foreground">{f.name || ["File", i + 1].join(" ")}</span>
                  <span className="truncate text-xs text-muted-foreground">
                    {!f.name ? "Saved" : f.id ? "Not saved yet" : "The preview keeps this file on this screen only. It is not saved."}
                  </span>
                </span>
                <Button variant="ghost" size="sm" onClick={() => props.onRemove(f.key)} aria-label={["Remove file", i + 1].join(" ")}>Remove</Button>
              </li>
            ))}
          </ul>
        )}
        {pickError ? <p role="alert" className="text-xs text-destructive">{pickError}</p> : null}
        {typeof door.pickFile === "function" ? (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <Button variant="secondary" size="sm" icon="Paperclip" loading={picking} disabled={picking || full} onClick={props.onPick}>{props.add}</Button>
              {picking ? <Button variant="ghost" size="sm" onClick={props.onSkipPick}>Skip this file</Button> : null}
            </div>
            <span className="text-xs text-muted-foreground">
              {picking ? "You can save when the file is here, or skip it." : full ? ["Up to", MAX_FILES, "files."].join(" ") : ""}
            </span>
          </div>
        ) : (
          <p className="text-xs text-muted-foreground">{NO_FILES_HERE}</p>
        )}
      </CardContent>
    </Card>
  );
}

interface EditorProps<T> extends Pick {
  form: T;
  /** The words of each problem, shown after the first try to save. */
  problems: Record<string, string>;
  /** True while a save waits. The fields are off then, because the save already holds the values that it writes. */
  busy: boolean;
  /** One change of the form. It gets the newest form. */
  onChange: (change: (form: T) => T) => void;
}

/** The editor of one candidate: who, for which opening, from where, and the resume. */
export function CandidateEditor(props: EditorProps<CandidateForm> & { choices: readonly Person[]; openings: readonly OpeningRow[] }) {
  const { form, problems, choices, openings, busy, onChange } = props;
  const set = <K extends keyof CandidateForm>(key: K, value: CandidateForm[K]) => onChange((f) => ({ ...f, [key]: value }));
  return (
    <fieldset disabled={busy} className="@container m-0 flex min-w-0 flex-col gap-4 border-0 p-0">
      <Card>
        <CardHeader>
          <CardTitle>The candidate</CardTitle>
          <CardDescription>Keep only what the hiring needs. The app has no field for age, gender, family or religion on purpose, and no photo.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-3 @[44rem]:grid-cols-2">
          <div className="@[44rem]:col-span-2">
            <Field id="c-name" label="Name" error={problems.name}>
              <Input id="c-name" value={form.name} placeholder="Full name" autoComplete="off" onChange={(e) => set("name", e.target.value)} {...errorProps("c-name", problems.name)} />
            </Field>
          </div>
          <Field id="c-email" label="Email" error={problems.email} hint="Optional.">
            <Input id="c-email" type="email" value={form.email} placeholder="name@mail.in" autoComplete="off" onChange={(e) => set("email", e.target.value)} {...errorProps("c-email", problems.email)} />
          </Field>
          <Field id="c-phone" label="Phone" error={problems.phone} hint="Optional. Ten digits are read as an Indian number.">
            <Input id="c-phone" type="tel" value={form.phone} placeholder="98765 43210" autoComplete="off" onChange={(e) => set("phone", e.target.value)} {...errorProps("c-phone", problems.phone)} />
          </Field>
          <Field id="c-opening" label="Opening" error={problems.opening}>
            <Select value={form.opening} onValueChange={(v) => set("opening", v)}>
              <SelectTrigger aria-label="Opening"><SelectValue placeholder="Choose" /></SelectTrigger>
              <SelectContent>
                {openings.map((o) => <SelectItem key={o.id} value={o.id}>{openingName(o)}</SelectItem>)}
              </SelectContent>
            </Select>
          </Field>
          <Field id="c-source" label="Source">
            <Select value={form.source} onValueChange={(v) => set("source", v as Source)}>
              <SelectTrigger aria-label="Source"><SelectValue placeholder="Where the candidate came from" /></SelectTrigger>
              <SelectContent>
                {SOURCES.map((s) => <SelectItem key={s.id} value={s.id}>{s.label}</SelectItem>)}
              </SelectContent>
            </Select>
          </Field>
          {form.id ? (
            <p className="text-xs text-muted-foreground @[44rem]:col-span-2">Change the owner and the stage on the page of the candidate. Each one saves in one step.</p>
          ) : (
            <div className="@[44rem]:col-span-2">
              <Field id="c-owner" label="Owner">
                <OwnerPicker id="c-owner-email" value={form.owner} valueName={form.ownerName} choices={choices}
                  typed={form.ownerTyped} onTyped={(text) => onChange((f) => ({ ...f, ownerTyped: text }))} error={problems.owner}
                  onPick={(p) => onChange((f) => ({ ...f, owner: p?.email ?? "", ownerName: p?.name ?? "", ownerTyped: undefined }))} />
              </Field>
            </div>
          )}
        </CardContent>
      </Card>
      <FilesEditor {...props} title="Resume" hint="The resume, and a portfolio or a test. A photo loses its location when it uploads." add="Add a resume"
        empty="No resume yet." files={form.files} onRemove={(key) => onChange((f) => ({ ...f, files: f.files.filter((x) => x.key !== key) }))} />
    </fieldset>
  );
}

/** The editor of one opening: the job, the place, the seats and the day to fill it by. */
export function OpeningEditor(props: EditorProps<OpeningForm>) {
  const { form, problems, busy, onChange } = props;
  const set = <K extends keyof OpeningForm>(key: K, value: OpeningForm[K]) => onChange((f) => ({ ...f, [key]: value }));
  return (
    <fieldset disabled={busy} className="@container m-0 flex min-w-0 flex-col gap-4 border-0 p-0">
      <Card>
        <CardHeader>
          <CardTitle>The opening</CardTitle>
          <CardDescription>One opening is one job in one place. Its seats say how many people you want to hire for it.</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-3 @[44rem]:grid-cols-2">
          <div className="@[44rem]:col-span-2">
            <Field id="o-title" label="Job title" error={problems.title}>
              <Input id="o-title" value={form.title} placeholder="Sales executive" autoComplete="off" onChange={(e) => set("title", e.target.value)} {...errorProps("o-title", problems.title)} />
            </Field>
          </div>
          <Field id="o-team" label="Team" error={problems.team}>
            <Input id="o-team" value={form.team} placeholder="Sales" autoComplete="off" onChange={(e) => set("team", e.target.value)} {...errorProps("o-team", problems.team)} />
          </Field>
          <Field id="o-location" label="Location" error={problems.location}>
            <Input id="o-location" value={form.location} placeholder="Pune" autoComplete="off" onChange={(e) => set("location", e.target.value)} {...errorProps("o-location", problems.location)} />
          </Field>
          <Field id="o-seats" label="Seats" error={problems.seats} hint="How many people to hire.">
            <Input id="o-seats" inputMode="numeric" value={form.seats} autoComplete="off" onChange={(e) => set("seats", e.target.value)} {...errorProps("o-seats", problems.seats)} />
          </Field>
          <Field id="o-target" label="Fill by" error={problems.targetDate} hint="Optional.">
            <Input id="o-target" type="date" value={form.targetDate} onChange={(e) => set("targetDate", e.target.value)} {...errorProps("o-target", problems.targetDate)} />
          </Field>
          {form.id ? (
            <p className="text-xs text-muted-foreground @[44rem]:col-span-2">Change the status on the page of the opening. It saves in one step.</p>
          ) : (
            <Field id="o-status" label="Status">
              <Select value={form.status} onValueChange={(v) => set("status", v as OpeningStatus)}>
                <SelectTrigger aria-label="Status"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {OPENING_STATUSES.map((s) => <SelectItem key={s.id} value={s.id}>{s.label}</SelectItem>)}
                </SelectContent>
              </Select>
            </Field>
          )}
        </CardContent>
      </Card>
      <FilesEditor {...props} title="Job description" hint="The text that you send to candidates and job boards, as a PDF or a photo." add="Add a file"
        empty="No file yet." files={form.files} onRemove={(key) => onChange((f) => ({ ...f, files: f.files.filter((x) => x.key !== key) }))} />
    </fieldset>
  );
}
