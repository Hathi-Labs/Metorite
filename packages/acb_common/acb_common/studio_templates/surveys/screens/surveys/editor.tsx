import { useEffect, useRef, useState, type KeyboardEvent, type ReactNode } from "react";

import {
  Alert, AlertDescription, AlertTitle, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, FileView, Icon, Input, Label, Select, SelectContent, SelectItem,
  SelectTrigger, SelectValue, Textarea,
} from "@cc/ui/blocks";
import type { StudioDataDoor } from "@cc/ui/blocks";

import { MAX_FILES, MAX_ITEMS, NOBODY, itemBoxes, type EditForm, type FileItem, type ItemBox, type Person, type SurveyForm } from "./data";
import { CHECKLISTS, emailOf, nearDay } from "./surveying";

/** A small line of help. */
export const Hint = ({ children }: { children: ReactNode }) => <p className="text-xs text-muted-foreground">{children}</p>;

/** What is wrong, or nothing. With an `id` it belongs to a box, and `errorProps` of that box names it. */
export const Wrong = ({ id, text }: { id?: string; text?: string | null }) => (text ? <p id={id} role={id ? undefined : "alert"} className="text-xs text-destructive">{text}</p> : null);

/** Brings a result or a question into view: on a phone the button of the press can be far below it. The focus stays where it is. */
export function InView({ on, children }: { on: unknown; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    box.current?.scrollIntoView({ block: "nearest", behavior: "instant" });
  }, [on]);
  return <div ref={box} className="scroll-mt-4">{children}</div>;
}

export function Field(props: { id: string; label: string; error?: string; children: ReactNode; hint?: string }) {
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <Label htmlFor={props.id}>{props.label}</Label>
      {props.children}
      {props.error ? (
        <p id={`${props.id}-error`} className="text-xs text-destructive">{props.error}</p>
      ) : props.hint ? (
        <Hint>{props.hint}</Hint>
      ) : null}
    </div>
  );
}

export const errorProps = (id: string, error?: string) =>
  error ? { "aria-invalid": true as const, "aria-describedby": `${id}-error` } : {};

/** The screen owns the pick, so a late file reaches only the survey that was open at the click. */
export interface Pick {
  door: StudioDataDoor;
  picking: boolean;
  pickError: string | null;
  /** The item of the checklist whose button asked for the file, or "". */
  pickAt: string;
  /** Asks the page for a file. The editor takes a drawing, and the page of a survey takes a photo for an item, or for no item. */
  onPick: (item?: string) => void;
  onSkipPick: () => void;
}

const NONE = "none";
const OTHER = "other";

/** The app cannot read the list of members, so the page says it. A typed text with no whole email is a name with no email, and the save names it. */
function SurveyorPicker(props: { id: string; value: Person; choices: readonly Person[]; disabled: boolean; error?: string; onPick: (p: Person) => void }) {
  const { id, value, choices, disabled, error, onPick } = props;
  const [other, setOther] = useState(!value.email && !!value.name);
  const [typed, setTyped] = useState(value.email ? "" : value.name.trim());
  // A surveyor that the list does not hold still shows, by name.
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
        <SelectTrigger aria-label="Surveyor"><SelectValue placeholder="Nobody yet" /></SelectTrigger>
        <SelectContent>
          <SelectItem value={NONE}>Nobody yet</SelectItem>
          {known.map((c) => <SelectItem key={c.email} value={c.email}>{c.name}</SelectItem>)}
          <SelectItem value={OTHER}>Another member...</SelectItem>
        </SelectContent>
      </Select>
      {other ? (
        <Field id={id} label="Work email of the surveyor" error={error} hint="The app cannot check the list of members, so check the spelling.">
          <Input id={id} type="email" value={typed} placeholder="name@company.in" autoComplete="off" disabled={disabled} onChange={(e) => type(e.target.value)} {...errorProps(id, error)} />
        </Field>
      ) : error ? <p className="text-xs text-destructive">{error}</p> : null}
    </div>
  );
}

export function PlanFields(props: {
  id: string; day: string; surveyor: Person; choices: readonly Person[]; today: string; disabled: boolean; dayError?: string; dayHint?: string; surveyorError?: string;
  onChange: (change: { day?: string; surveyor?: Person }) => void;
}) {
  const { id, day, today, disabled, onChange } = props;
  const dayId = `${id}-day`;
  return (
    <div className="grid gap-3 @[32rem]:grid-cols-2">
      <Field id={dayId} label="Day" error={props.dayError} hint={day && day < today ? "This day is past, so the survey shows as late." : props.dayHint}>
        <Input id={dayId} type="date" value={day} onChange={(e) => onChange({ day: e.target.value })} {...errorProps(dayId, props.dayError)} />
      </Field>
      <Field id={`${id}-surveyor`} label="Surveyor">
        <SurveyorPicker id={`${id}-email`} value={props.surveyor} choices={props.choices} disabled={disabled} error={props.surveyorError} onPick={(p) => onChange({ surveyor: p })} />
      </Field>
    </div>
  );
}

interface EditorProps extends Pick {
  form: EditForm;
  saved: SurveyForm | null;
  /** True for a new survey that takes the brief and the checklist of another one. */
  copied: boolean;
  choices: readonly Person[];
  today: string;
  problems: Record<string, string>;
  /** True while a save waits. The fields are off then, because the save already holds the values that it writes. */
  busy: boolean;
  onChange: (change: (form: EditForm) => EditForm) => void;
}

export function SurveyEditor(props: EditorProps) {
  const { form, copied, problems, busy, onChange } = props;
  const isNew = !form.id;
  const set = (change: Partial<EditForm>) => onChange((f) => ({ ...f, ...change }));
  const bind = (key: "site" | "address" | "customer" | "contact" | "phone" | "brief" | "notes") => {
    const id = `s-${key}`;
    return { id, value: form[key], onChange: (e: { target: { value: string } }) => set({ [key]: e.target.value }), ...errorProps(id, problems[key]) };
  };
  return (
    <fieldset disabled={busy} className="@container m-0 flex min-w-0 flex-col gap-4 border-0 p-0">
      {copied ? (
        <Alert icon="Info">
          <div className="min-w-0"><AlertTitle>A new survey like the other one</AlertTitle><AlertDescription>It takes the checklist and what to find out. Enter the site and the day.</AlertDescription></div>
        </Alert>
      ) : null}
      {problems.same ? <p role="alert" className="text-sm text-destructive">{problems.same}</p> : null}
      <Card>
        <CardHeader><CardTitle>The site</CardTitle><CardDescription>The surveyor sees this on the phone.</CardDescription></CardHeader>
        <CardContent className="grid gap-3 @[44rem]:grid-cols-2">
          <Field id="s-site" label="Site" error={problems.site}><Input {...bind("site")} placeholder="Roof of plant 2" autoComplete="off" /></Field>
          <Field id="s-customer" label="Customer" error={problems.customer} hint="Optional."><Input {...bind("customer")} placeholder="Company or person" autoComplete="off" /></Field>
          <div className="@[44rem]:col-span-2"><Field id="s-address" label="Address" error={problems.address} hint="Optional."><Textarea {...bind("address")} rows={2} placeholder="Plot 14, MIDC Phase 2, Chakan, Pune 410501" /></Field></div>
          <Field id="s-contact" label="Contact at the site" error={problems.contact} hint="Optional. The person to ask for."><Input {...bind("contact")} placeholder="Farah Shaikh" autoComplete="off" /></Field>
          <Field id="s-phone" label="Phone of the contact" error={problems.phone} hint="Optional."><Input {...bind("phone")} type="tel" inputMode="tel" placeholder="+91 98000 10101" autoComplete="off" /></Field>
        </CardContent>
      </Card>

      <Card>
        <CardHeader><CardTitle>The task</CardTitle></CardHeader>
        <CardContent className="flex flex-col gap-3">
          <Field id="s-brief" label="What to find out" error={problems.brief}><Textarea {...bind("brief")} rows={3} placeholder="Can the roof carry 40 kW of solar panels? Where can the cables go?" /></Field>
          <Field id="s-notes" label="Notes for the team" error={problems.notes} hint="Optional. The text of the report never holds them."><Textarea {...bind("notes")} rows={2} placeholder="Ask for the gate pass at gate 2" /></Field>
        </CardContent>
      </Card>

      <ChecklistEditor {...props} />
      <Drawings {...props} />

      <Card>
        <CardHeader>
          <CardTitle>The plan</CardTitle>
          {isNew ? <CardDescription>You can choose the surveyor later. A survey with no surveyor waits under Needs action.</CardDescription> : null}
        </CardHeader>
        <CardContent>
          {isNew ? <PlanFields id="s" day={form.day} surveyor={form.surveyor} choices={props.choices} today={props.today} disabled={busy} dayError={problems.day} surveyorError={problems.surveyor} onChange={set} />
            : <p className="text-sm text-muted-foreground">{`${nearDay(form.day, props.today)}, ${form.surveyor.name || form.surveyor.email || "no surveyor yet"}. The page of the survey changes the day and the surveyor, so the history keeps the old plan.`}</p>}
        </CardContent>
      </Card>
    </fieldset>
  );
}

/** The checklist: a ready one to start from, then each line with its place. Enter in a line adds the next one. */
function ChecklistEditor({ form, problems, onChange }: EditorProps) {
  // The line that the member added last, so the focus goes there.
  const [added, setAdded] = useState<string | null>(null);
  const { checks } = form;
  const full = checks.length >= MAX_ITEMS;
  const setChecks = (change: (list: ItemBox[]) => ItemBox[]) => onChange((f) => ({ ...f, checks: change(f.checks) }));
  const addAfter = (at: number) => {
    if (full) return;
    const [line] = itemBoxes([""]);
    setAdded(line.key);
    setChecks((list) => [...list.slice(0, at), line, ...list.slice(at)]);
  };
  const move = (at: number, by: number) => setChecks((list) => {
    const out = [...list];
    const [line] = out.splice(at, 1);
    out.splice(at + by, 0, line);
    return out;
  });
  const take = (items: readonly string[]) => setChecks((list) => {
    const filled = list.filter((c) => c.label.trim());
    const held = new Set(filled.map((c) => c.label.trim().toLowerCase()));
    return [...filled, ...itemBoxes(items.filter((i) => !held.has(i.toLowerCase())))].slice(0, Math.max(MAX_ITEMS, filled.length));
  });
  const onKey = (e: KeyboardEvent<HTMLInputElement>, at: number) => {
    if (e.key !== "Enter" || e.nativeEvent.isComposing) return;
    e.preventDefault();
    addAfter(at + 1);
  };
  return (
    <Card>
      <CardHeader>
        <CardTitle>{checks.length ? `Checklist (${checks.length})` : "Checklist"}</CardTitle>
        <CardDescription>The surveyor answers each line with OK, Problem or Not applicable.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <div className="flex flex-col gap-1.5">
          <Hint>{checks.length ? "Add the lines of a ready checklist" : "Start from a ready checklist"}</Hint>
          <div className="flex flex-wrap gap-2">
            {CHECKLISTS.map((c) => <Button key={c.id} variant="secondary" size="sm" disabled={full} onClick={() => take(c.items)}>{c.label}</Button>)}
          </div>
        </div>
        {checks.length ? (
          <ol className="flex flex-col gap-2" aria-label="Lines of the checklist">
            {checks.map((c, i) => (
              <li key={c.key} className="flex flex-col gap-1">
                <div className="flex min-w-0 items-center gap-1">
                  <span aria-hidden className="w-6 shrink-0 text-right text-xs tabular-nums text-muted-foreground">{i + 1}</span>
                  <div className="min-w-0 flex-1 px-1">
                    {c.locked ? <p className="break-words text-sm text-foreground">{c.label}</p> : (
                      <Input id={`s-${c.key}`} aria-label={`Line ${i + 1}`} value={c.label} autoComplete="off" autoFocus={c.key === added} onKeyDown={(e) => onKey(e, i)}
                        onChange={(e) => { const { value } = e.target; setChecks((list) => list.map((x) => (x.key === c.key ? { ...x, label: value } : x))); }} {...errorProps(`s-${c.key}`, problems[c.key])} />
                    )}
                  </div>
                  <Button variant="ghost" size="icon-sm" icon="ArrowUp" aria-label={`Move line ${i + 1} up`} disabled={i === 0} onClick={() => move(i, -1)} />
                  <Button variant="ghost" size="icon-sm" icon="ArrowDown" aria-label={`Move line ${i + 1} down`} disabled={i === checks.length - 1} onClick={() => move(i, 1)} />
                  {c.locked ? <span title="It has an answer or a photo" className="flex w-8 shrink-0 justify-center text-muted-foreground"><Icon name="Lock" size={14} /></span>
                    : <Button variant="ghost" size="icon-sm" icon="X" aria-label={`Remove line ${i + 1}`} onClick={() => setChecks((list) => list.filter((x) => x.key !== c.key))} />}
                </div>
                {problems[c.key] ? <p id={`s-${c.key}-error`} className="pl-8 text-xs text-destructive">{problems[c.key]}</p> : null}
              </li>
            ))}
          </ol>
        ) : null}
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="secondary" size="sm" icon="Plus" disabled={full} onClick={() => addAfter(checks.length)}>Add a line</Button>
          {checks.some((c) => !c.locked) ? <Button variant="ghost" size="sm" onClick={() => setChecks((list) => list.filter((c) => c.locked))}>Empty the list</Button> : null}
        </div>
        {checks.some((c) => c.locked) ? <Hint>A line with a lock has an answer or a photo. Its words stay, and it stays on the list.</Hint> : null}
        {full ? <Hint>{`A checklist holds at most ${MAX_ITEMS} lines.`}</Hint> : null}
        <Wrong text={problems.checks} />
      </CardContent>
    </Card>
  );
}

function Drawings(props: EditorProps) {
  const { form, picking, problems, onChange } = props;
  const full = form.files.length >= MAX_FILES;
  const remove = (f: FileItem) => onChange((e) => ({ ...e, files: e.files.filter((x) => x.key !== f.key) }));
  return (
    <Card>
      <CardHeader><CardTitle>Drawings and papers</CardTitle><CardDescription>Optional. An image or a PDF that the surveyor needs at the site.</CardDescription></CardHeader>
      <CardContent className="flex flex-col gap-2">
        {form.files.length ? (
          <ul className="flex flex-col gap-2" aria-label="Drawings and papers">
            {form.files.map((f, i) => (
              <li key={f.key} className="flex min-w-0 items-center gap-3 rounded-lg border border-border px-3 py-2">
                <Icon name="Paperclip" size={16} className="shrink-0 text-muted-foreground" />
                <span className="flex min-w-0 flex-1 flex-col">
                  <span className="truncate text-sm text-foreground">{f.name || `Paper ${i + 1}`}</span>
                  <span className="text-xs text-muted-foreground">{!f.name ? "Saved" : f.id ? "Not saved yet" : "This preview does not save it"}</span>
                </span>
                <Button variant="ghost" size="sm" aria-label={`Remove paper ${i + 1}`} onClick={() => remove(f)}>Remove</Button>
              </li>
            ))}
          </ul>
        ) : null}
        <PickButton {...props} label="Add a drawing or a paper" full={full} />
        {full ? <Hint>{`A survey holds at most ${MAX_FILES} drawings and papers.`}</Hint> : null}
        <Wrong text={problems.files} />
      </CardContent>
    </Card>
  );
}

const Waiting = () => <p role="status" className="text-xs text-muted-foreground">Waiting for the file. A save waits for it too.</p>;

/** The wait and the error of a pick, away from the button of the photo page. */
export function PickState({ picking, pickError, onSkipPick }: Pick) {
  if (picking) return <div className="flex flex-wrap items-center gap-2"><Waiting /><Button variant="ghost" size="sm" onClick={onSkipPick}>Skip this file</Button></div>;
  return pickError ? <InView on={pickError}><Wrong text={pickError} /></InView> : null;
}

export function PickButton(props: Pick & { label: string; full: boolean; big?: boolean }) {
  const { picking } = props;
  if (typeof props.door.pickFile !== "function") return <Hint>This page cannot attach a file here. File uploads are off for this workspace, or this is a test view of the app.</Hint>;
  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="secondary" size={props.big ? "md" : "sm"} icon={props.big ? "Camera" : "Paperclip"} className={props.big ? "h-11 flex-1" : undefined} loading={picking} disabled={picking || props.full} onClick={() => props.onPick()}>{props.label}</Button>
        {picking ? <Button variant="ghost" size="sm" onClick={props.onSkipPick}>Skip this file</Button> : null}
      </div>
      {picking ? <Waiting /> : null}
      <Wrong text={props.pickError} />
    </>
  );
}

/** One stored file with a button that shows it. Each open reads the whole file, so it opens on a click. */
export function StoredFile(props: { door: StudioDataDoor; object: string; record: string; field: string; file: string; label: string; detail?: string; children?: ReactNode }) {
  const [shown, setShown] = useState(false);
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <div className="flex min-w-0 items-center gap-3">
        <Icon name="Paperclip" size={16} className="shrink-0 text-muted-foreground" />
        <span className="flex min-w-0 flex-1 flex-col">
          <span className="break-words text-sm text-foreground">{props.label}</span>
          {props.detail ? <span className="break-words text-xs text-muted-foreground">{props.detail}</span> : null}
        </span>
        <Button variant="ghost" size="sm" aria-expanded={shown} aria-label={`${shown ? "Hide" : "Open"} ${props.label}`} onClick={() => setShown(!shown)}>{shown ? "Hide" : "Open"}</Button>
      </div>
      {shown ? <FileView door={props.door} object={props.object} record={props.record} field={props.field} value={{ id: props.file }} /> : null}
      {props.children}
    </div>
  );
}
