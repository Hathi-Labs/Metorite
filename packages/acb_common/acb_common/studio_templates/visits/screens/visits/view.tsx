import { useState } from "react";

import {
  Alert, AlertDescription, AlertTitle, Badge, Button, Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle, FileView, Icon, Input, Textarea, Timeline,
} from "@cc/ui/blocks";
import type { StudioDataDoor } from "@cc/ui/blocks";

import {
  MAX_FILES, allows, boxOf, draftOf, draftProblems, holdsDraft, lineCount, lineDetail, reportLabel, takes, waitsForVisit,
  type Action, type BoxId, type Boxes, type Draft, type FileItem, type Person, type ReportKey, type VisitForm, type VisitRow,
} from "./data";
import { Field, PlanFields, errorProps, hoursLine } from "./editor";
import { KINDS, customerReport, dayOf, isLate, isLive, lateText, nearDay, nextStep, plural, statusOf, whenText, type BadgeTone, type Standing } from "./visiting";

/** The badges of a visit, in the one order of the app: what needs a look, then its status. */
export function badgesOf(v: Standing, now: number, waits = false): { label: string; tone: BadgeTone }[] {
  const status = statusOf(v.status);
  return [
    ...(isLate(v, now) ? [{ label: "Late", tone: "destructive" as const }] : []),
    ...(v.status === "planned" && !v.engineer ? [{ label: "No engineer", tone: "warning" as const }] : []),
    ...(waits ? [{ label: "Follow-up", tone: "warning" as const }] : []),
    { label: status.label, tone: status.badge },
  ];
}

/** The types of a photo that the store takes: an image, or a PDF such as a signed sheet. The store refuses each other type. */
export const FILE_TYPES = "image/*,.pdf";

/** The file pick of the screen. The screen owns it, so a late file reaches only the visit that was open at the click. */
export interface Pick {
  door: StudioDataDoor;
  /** True while a photo uploads. */
  picking: boolean;
  /** The words of the last pick that failed, or null. */
  pickError: string | null;
  onPick: () => void;
  onSkipPick: () => void;
}

interface ViewProps extends Pick {
  form: VisitForm;
  sample: boolean;
  today: string;
  now: number;
  rows: readonly VisitRow[];
  choices: readonly Person[];
  /** Why the check for two visits at one time can miss a visit, or "". */
  partial: string;
  /** The visit that follows this one. */
  next: VisitRow | undefined;
  busy: boolean;
  /** True for a moment after a change. The next step is off then, so a second tap never takes a step that nobody read. */
  resting: boolean;
  /** False when the page has sent its changes. */
  canWrite: boolean;
  /** Why the viewer may not write, or null. A viewer with no email writes nothing. */
  block: string | null;
  panel: BoxId | null;
  onPanel: (panel: BoxId | null) => void;
  /** The text of each form. The screen owns it, so a change on one form loses no text of another one. */
  boxes: Boxes;
  onBoxes: (change: (boxes: Boxes) => Boxes) => void;
  /** The action that the member tried to send, so its problems show. */
  tried: Action | null;
  onSend: (draft: Draft) => void;
  onFollowUp: () => void;
  /** Opens another visit by its id. */
  onOpen: (id: string, label: string) => void;
  /** Reads the next older lines of the history. Left out when no more can load. */
  onOlder?: () => void;
  loadingOlder: boolean;
}

/** The page of one visit: where and when, the one next step, the report, and the history. The step comes before the rest on a phone. */
export function VisitView(props: ViewProps) {
  const { form, sample, now, today, next } = props;
  const waits = waitsForVisit(form, next);
  const late = lateText(form, now);
  return (
    <div className="@container flex flex-col gap-4">
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <CardTitle className="break-words">{form.customer || "No customer yet"}</CardTitle>
              <CardDescription className="mt-1 break-words">
                {[nearDay(dayOf(form), today), hoursLine(form)].join(", ")}
                {late ? <span className="font-medium text-destructive">{[" · ", late].join("")}</span> : null}
              </CardDescription>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {sample ? <Badge variant="outline">Sample</Badge> : null}
              {badgesOf(form, now, waits).map((b) => <Badge key={b.label} variant={b.tone}>{b.label}</Badge>)}
            </div>
          </div>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <SiteFacts form={form} />
          {form.why && !isLive(form) && form.status !== "done" ? (
            <Alert icon="TriangleAlert" className="border-warning bg-warning/10">
              <div className="min-w-0"><AlertTitle>{form.status === "missed" ? "Why it was missed" : "Why it is cancelled"}</AlertTitle><AlertDescription className="break-words">{form.why}</AlertDescription></div>
            </Alert>
          ) : null}
        </CardContent>
      </Card>

      {props.block ? (
        <p className="flex items-start gap-2 text-sm text-muted-foreground">
          <Icon name="Lock" size={14} className="mt-0.5 shrink-0" /><span>{props.block}</span>
        </p>
      ) : null}

      <div className="grid min-w-0 items-start gap-4 @[64rem]:grid-cols-2">
        <div className="flex min-w-0 flex-col gap-4">
          <StepCard {...props} waits={waits} />
          {form.status === "done" ? <ReportCard {...props} /> : null}
        </div>
        <div className="flex min-w-0 flex-col gap-4">
          {form.notes ? (
            <Card>
              <CardHeader><CardTitle>Notes for the team</CardTitle></CardHeader>
              <CardContent><p className="whitespace-pre-line break-words text-sm text-foreground">{form.notes}</p></CardContent>
            </Card>
          ) : null}
          <HistoryCard {...props} />
        </div>
      </div>
    </div>
  );
}

/** Text that a press selects whole, so one more press copies it. The frame of an app opens no phone and no map. */
function Copyable({ label, text }: { label: string; text: string }) {
  return (
    <span tabIndex={0} role="textbox" aria-readonly aria-label={label} title="Press to select it, then copy it"
      onClick={(e) => { const s = window.getSelection(); s?.selectAllChildren(e.currentTarget); }}
      className="cursor-text select-text whitespace-pre-line break-words rounded-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">{text}</span>
  );
}

/** Where to go, who to ask for, and what to do. */
function SiteFacts({ form }: { form: VisitForm }) {
  // Each icon stays in an `icon:` pair. The frame loads only the icons that it finds in the text of the files.
  const row = ({ label, icon }: { label: string; icon: string }, text: string, copy = false) => (
    <div className="flex min-w-0 items-start gap-2.5">
      <Icon name={icon} size={16} className="mt-0.5 shrink-0 text-muted-foreground" />
      <div className="min-w-0">
        <p className="text-xs text-muted-foreground">{label}</p>
        {copy && text ? <Copyable label={label} text={text} /> : <p className={text ? "whitespace-pre-line break-words text-foreground" : "text-muted-foreground"}>{text || "Not set"}</p>}
      </div>
    </div>
  );
  return (
    <div className="grid min-w-0 gap-3 text-sm @[44rem]:grid-cols-2 @[64rem]:grid-cols-4">
      {row({ label: "Site", icon: "MapPin" }, form.address, true)}
      <div className="flex min-w-0 flex-col gap-3">{row({ label: "Contact", icon: "User" }, form.contact, true)}{form.phone ? row({ label: "Phone", icon: "Phone" }, form.phone, true) : null}</div>
      {row({ label: "What to do", icon: "ClipboardList" }, form.job)}
      {row({ label: "Engineer", icon: "Wrench" }, form.engineerName || form.engineer || "Nobody yet")}
    </div>
  );
}

/** The one next step of the visit, big enough for a thumb, and the few other things that a member can do. */
function StepCard(props: ViewProps & { waits: boolean }) {
  const { form, busy, block, resting, canWrite, panel, onPanel, sample, next, waits } = props;
  const off = busy || !!block;
  const step = nextStep(form, waits);
  const main: Action | null = allows(form, "go") ? "go" : form.status === "on the way" ? "arrive" : null;
  const shown = panel && takes(form, panel) ? panel : form.status === "on site" ? "report" : null;
  const others: { id: BoxId; label: string }[] = [
    ...(form.status === "done" ? [{ id: "report" as const, label: "Correct the report" }] : []),
    ...(allows(form, "plan") ? [{ id: "plan" as const, label: isLive(form) ? (form.engineer ? "Change the plan" : "Choose the engineer") : "Plan it again" }] : []),
    ...(allows(form, "miss") ? [{ id: "miss" as const, label: "Missed" }] : []),
    ...(allows(form, "cancel") ? [{ id: "cancel" as const, label: "Cancel the visit" }] : []),
  ];
  const send = (action: Action) => props.onSend(draftOf(props.boxes, action, form));
  // An open form names itself, so the card never asks for a button that is not on the page.
  const open = shown === "plan" ? (isLive(form) && !form.engineer ? { title: "Choose the engineer", text: "The visit can start when it has one." }
    : { title: isLive(form) ? "Change the plan" : "Plan it again", text: "The history keeps the plan of before." })
    : shown === "miss" ? { title: "The visit did not happen", text: "Say why, so that the coordinator can plan it again." }
      : shown === "cancel" ? { title: "Cancel the visit", text: "Say why. The visit then leaves the day of the engineer." }
        : shown === "report" && form.status === "done" ? { title: "Correct the report", text: "The history keeps the words of before." } : null;
  return (
    <Card role="region" aria-label="Next step">
      <CardHeader>
        <CardTitle>{open ? open.title : step ? "Next step" : form.status === "done" ? "Done" : "Cancelled"}</CardTitle>
        <CardDescription className="break-words">{open ? open.text : step || (form.status === "done" ? "Nothing is left to do." : "Nothing is left to do. You can plan it again.")}</CardDescription>
      </CardHeader>
      <fieldset disabled={off} className="m-0 min-w-0 border-0 p-0">
        <CardContent className="flex flex-col gap-3">
          {main && !shown ? (
            <Button variant="primary" icon={main === "go" ? "Truck" : "MapPin"} className="h-12 w-full text-base" loading={busy} disabled={off || !canWrite || resting} onClick={() => send(main)}>
              {main === "go" ? "I am on my way" : "I am on site"}
            </Button>
          ) : null}
          {main === "go" && !shown ? <Button variant="ghost" size="sm" disabled={off || !canWrite || resting} onClick={() => send("arrive")}>I am there already</Button> : null}
          {waits && !shown ? (
            next ? <Button variant="primary" icon="CalendarPlus" className="h-12 w-full text-base" onClick={() => props.onOpen(next.id, next.code)}>Open the cancelled follow-up</Button>
              : <Button variant="primary" icon="CalendarPlus" className="h-12 w-full text-base" disabled={off || sample} onClick={props.onFollowUp}>Plan the follow-up</Button>
          ) : null}
          {waits && !shown && !next && sample ? <p className="text-xs text-muted-foreground">On your own report, this opens a new visit with the customer and the site filled in.</p> : null}
          {form.status === "done" && form.followUp.trim() && next && !waits ? (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border px-3 py-2 text-sm">
              <span className="min-w-0 break-words text-foreground">{["The follow-up is", statusOf(next.status).label.toLowerCase(), ["(", whenText(next.startsAt), ")"].join("")].join(" ")}</span>
              <Button variant="secondary" size="sm" onClick={() => props.onOpen(next.id, next.code)}>Open it</Button>
            </div>
          ) : null}
          {form.follows ? <Button variant="ghost" size="sm" icon="ArrowLeft" className="self-start" onClick={() => props.onOpen(form.follows, "The first visit")}>Open the visit before this one</Button> : null}
          {shown ? <PanelForm key={shown} {...props} panel={shown} off={off || !canWrite} /> : null}
          <div className="flex flex-wrap gap-2">
            {others.filter((o) => o.id !== shown).map((o) => <Button key={o.id} variant="secondary" size="sm" onClick={() => onPanel(o.id)}>{o.label}</Button>)}
            {shown && shown !== "report" ? <Button variant="ghost" size="sm" onClick={() => onPanel(null)}>Close this form</Button> : null}
            {shown === "report" && form.status === "done" ? <Button variant="ghost" size="sm" onClick={() => onPanel(null)}>Close this form</Button> : null}
          </div>
          {holdsDraft(form) ? <p className="text-xs text-muted-foreground">A draft of the report is saved. It shows again when the visit is on site.</p> : null}
          {sample ? <p className="text-xs text-muted-foreground">On a sample, a change shows on this page only.</p> : null}
        </CardContent>
      </fieldset>
    </Card>
  );
}

const REASONS: Record<"miss" | "cancel", { label: string; placeholder: string; button: string; hint: string }> = {
  miss: { label: "Why it did not happen", placeholder: "Nobody was at the site", button: "Mark as missed", hint: "The visit waits under To plan until it has a new time." },
  cancel: { label: "Why it is cancelled", placeholder: "The customer fixed it", button: "Cancel the visit", hint: "Nobody goes there. You can plan it again later." },
};

/** The form of one box: a new plan, a reason, or the report. */
function PanelForm(props: ViewProps & { panel: BoxId; off: boolean }) {
  const { form, panel, boxes, onBoxes, busy, block, off, onSend } = props;
  const problemsOf = (action: Action) => (props.tried === action ? draftProblems(form, draftOf(boxes, action, form)) : {});
  const same = (text?: string) => (text ? <p role="alert" className="text-xs text-destructive">{text}</p> : null);
  if (panel === "report") return <ReportForm {...props} problems={props.tried && boxOf(props.tried) === "report" ? problemsOf(props.tried) : {}} />;
  const draft = draftOf(boxes, panel, form);
  const problems = problemsOf(panel);
  const save = (label: string) => (
    <Button variant={panel === "plan" ? "primary" : "destructive"} size="sm" icon="Check" className="self-end" loading={busy} disabled={off} onClick={() => onSend(draft)}>{label}</Button>
  );
  if (panel === "plan") {
    const started = form.status === "on the way" || form.status === "on site";
    return (
      <div className="flex flex-col gap-3">
        <PlanFields id="c" when={draft.when} minutes={draft.minutes} engineer={draft.engineer} visit={form.id} rows={props.rows} choices={props.choices} today={props.today} now={props.now}
          disabled={busy || !!block} whenError={problems.when} engineerError={problems.engineer} partial={props.partial} whenHint={isLive(form) ? undefined : ["It was planned for", whenText(form.startsAt)].join(" ")}
          onChange={(c) => onBoxes((b) => ({ ...b, plan: { ...b.plan, ...c } }))} />
        <Field id="c-note" label="Note" error={problems.note} hint="Optional. Such as who asked for the change.">
          <Input id="c-note" value={boxes.plan.note} autoComplete="off" onChange={(e) => { const { value } = e.target; onBoxes((b) => ({ ...b, plan: { ...b.plan, note: value } })); }} {...errorProps("c-note", problems.note)} />
        </Field>
        {started ? <p className="text-xs text-muted-foreground">The visit goes back to Planned. Use this too after a wrong press.</p> : null}
        {same(problems.same)}
        {save("Save the plan")}
      </div>
    );
  }
  const text = REASONS[panel];
  return (
    <div className="flex flex-col gap-3">
      <Field id="c-note" label={text.label} error={problems.note} hint={text.hint}>
        <Textarea id="c-note" rows={2} value={boxes[panel].note} placeholder={text.placeholder} onChange={(e) => { const { value } = e.target; onBoxes((b) => ({ ...b, [panel]: { note: value } })); }} {...errorProps("c-note", problems.note)} />
      </Field>
      {save(text.button)}
    </div>
  );
}

/** The report of a visit on site, and its correction after the visit is done. */
function ReportForm(props: ViewProps & { problems: Partial<Record<string, string>>; off: boolean }) {
  const { form, boxes, onBoxes, busy, off, picking, sample, problems, onSend } = props;
  const done = form.status === "done";
  const { report, photos } = draftOf(boxes, "draft", form);
  const box = (key: ReportKey) => {
    const id = ["r", key].join("-");
    return { id, value: report[key], onChange: (e: { target: { value: string } }) => { const { value } = e.target; onBoxes((b) => ({ ...b, report: { ...b.report, [key]: value } })); }, ...errorProps(id, problems[key]) };
  };
  const send = (action: Action) => onSend(draftOf(boxes, action, form));
  const remove = (f: FileItem) => onBoxes((b) => ({ ...b, report: { ...b.report, added: b.report.added.filter((x) => x.key !== f.key),
    removed: f.id && !b.report.added.some((x) => x.key === f.key) ? [...b.report.removed, f.id] : b.report.removed } }));
  return (
    <div className="flex flex-col gap-3">
      <Field id="r-work" label={reportLabel("work")} error={problems.work}><Textarea {...box("work")} rows={4} placeholder="Changed the heater and set the belt. It ran for 30 minutes with no stop." /></Field>
      <Field id="r-parts" label={reportLabel("parts")} error={problems.parts} hint="Optional."><Textarea {...box("parts")} rows={2} placeholder="1 heater, 2 belts" /></Field>
      <Field id="r-followUp" label={reportLabel("followUp")} error={problems.followUp} hint="Optional. What is still to do. It then waits under To plan until it has a visit."><Textarea {...box("followUp")} rows={2} placeholder="Replace the worn rail" /></Field>
      <Field id="r-acceptedBy" label={reportLabel("acceptedBy")} error={problems.acceptedBy} hint="Optional. The person at the customer who accepted the work."><Input {...box("acceptedBy")} autoComplete="off" placeholder="Farah Shaikh" /></Field>
      <PhotoList {...props} files={photos} onRemove={remove} error={problems.photos} />
      <p className="text-xs text-muted-foreground">
        {done ? "The history keeps the words of before. The report for the customer changes too, so send it again if they have it." : "The report for the customer holds all of this, but not the photos. A reload of the page loses what you did not save."}
      </p>
      {problems.same ? <p role="alert" className="text-xs text-destructive">{problems.same}</p> : null}
      {picking ? <p role="status" className="text-xs text-muted-foreground">Waiting for the photo</p> : null}
      {done ? (
        <Button variant="primary" size="sm" icon="Check" className="self-end" loading={busy} disabled={off || picking} onClick={() => send("correct")}>Save the correction</Button>
      ) : (
        <div className="flex flex-col gap-2">
          <Button variant="primary" icon="CircleCheck" className="h-12 w-full text-base" loading={busy} disabled={off || picking || props.resting} onClick={() => send("finish")}>Finish the visit</Button>
          <Button variant="secondary" size="sm" disabled={off || picking || props.resting} onClick={() => send("draft")}>{sample ? "Try a draft" : "Save a draft"}</Button>
        </div>
      )}
    </div>
  );
}

/** The photos of the report form, with the button that adds one. "Skip this photo" ends the wait. */
function PhotoList(props: ViewProps & { files: readonly FileItem[]; onRemove: (f: FileItem) => void; error?: string }) {
  const { files, picking, sample } = props;
  const full = files.length >= MAX_FILES;
  if (sample) return <p className="text-xs text-muted-foreground">A sample takes no photo. On your own visit you can add one here.</p>;
  return (
    <div className="flex flex-col gap-2">
      <p className="text-sm font-medium text-foreground">Photos</p>
      {files.length ? (
        <ul className="flex flex-col gap-2" aria-label="Photos">
          {files.map((f, i) => (
            <li key={f.key} className="flex min-w-0 items-center gap-3 rounded-lg border border-border px-3 py-2">
              <Icon name="Paperclip" size={16} className="shrink-0 text-muted-foreground" />
              <span className="flex min-w-0 flex-1 flex-col">
                <span className="truncate text-sm text-foreground">{["Photo", i + 1].join(" ")}</span>
                <span className="truncate text-xs text-muted-foreground">{!f.name ? "Saved" : f.id ? [f.name, "not saved yet"].join(", ") : "This preview does not save it"}</span>
              </span>
              <Button variant="ghost" size="sm" aria-label={["Remove photo", i + 1].join(" ")} onClick={() => props.onRemove(f)}>Remove</Button>
            </li>
          ))}
        </ul>
      ) : null}
      {typeof props.door.pickFile === "function" ? (
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="secondary" size="sm" icon="Paperclip" loading={picking} disabled={picking || full} onClick={props.onPick}>Add a photo</Button>
          {picking ? <Button variant="ghost" size="sm" onClick={props.onSkipPick}>Skip this photo</Button> : null}
        </div>
      ) : <p className="text-xs text-muted-foreground">This page cannot attach a photo here. File uploads are off for this workspace, or this is a test view of the app.</p>}
      {full ? <p className="text-xs text-muted-foreground">{["A visit holds at most", MAX_FILES, "photos."].join(" ")}</p> : null}
      {props.pickError ?? props.error ? <p role="alert" className="text-xs text-destructive">{props.pickError ?? props.error}</p> : null}
    </div>
  );
}

/** The report of a visit that is done: the text for the customer, and the photos. */
function ReportCard({ form, door, sample }: ViewProps) {
  const [shown, setShown] = useState<string | null>(null);
  const text = customerReport(form);
  return (
    <Card role="region" aria-label="Report for the customer">
      <CardHeader>
        <CardTitle>Report for the customer</CardTitle>
        <CardDescription>Copy it into your own mail or message. The app sends nothing.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <Textarea readOnly rows={Math.min(18, Math.max(8, text.split("\n").length + 2))} aria-label="Text of the report" value={text} onFocus={(e) => e.currentTarget.select()} />
        <p className="text-xs text-muted-foreground">It leaves out the notes for the team and the photos. Add the photos to your message yourself.</p>
        {form.photos.length ? (
          <ul className="flex flex-col gap-2" aria-label="Photos of the visit">
            {form.photos.map((f, i) => (
              <li key={f.key} className="flex min-w-0 flex-col gap-2 rounded-lg border border-border px-3 py-2">
                <div className="flex min-w-0 items-center gap-3">
                  <Icon name="Paperclip" size={16} className="shrink-0 text-muted-foreground" />
                  <span className="min-w-0 flex-1 truncate text-sm text-foreground">{["Photo", i + 1].join(" ")}</span>
                  {/* Each open reads the whole file, so a photo opens on a click. */}
                  <Button variant="ghost" size="sm" aria-expanded={shown === f.id} onClick={() => setShown(shown === f.id ? null : f.id)}>{shown === f.id ? "Hide" : "Open"}</Button>
                </div>
                {shown === f.id && f.id && form.id ? <FileView door={door} object="visit" record={form.id} field="photos" value={{ id: f.id }} /> : null}
              </li>
            ))}
          </ul>
        ) : <p className="text-sm text-muted-foreground">{sample ? "No photo. A sample takes none." : "No photo. You can add one with Correct the report."}</p>}
      </CardContent>
    </Card>
  );
}

/** Each change of the visit, the newest first. */
function HistoryCard({ form, busy, onOlder, loadingOlder }: ViewProps) {
  const shown = form.lines.length;
  const count = lineCount(form);
  const cut = count > shown;
  return (
    <Card role="region" aria-label="History">
      <CardHeader>
        <CardTitle>History</CardTitle>
        <CardDescription>{!count ? "No line yet." : cut ? ["The newest", shown.toLocaleString("en-IN"), "of", plural(count, "line", "lines"), "show."].join(" ") : [plural(shown, "line", "lines"), shown === 1 ? "." : ", the newest first."].join("")}</CardDescription>
      </CardHeader>
      {shown ? (
        <CardContent>
          <Timeline items={form.lines.map((l) => ({
            id: l.key, who: KINDS[l.kind].label, when: [whenText(l.savedAt), l.author || "A member"].filter(Boolean).join(" · "), icon: KINDS[l.kind].icon, tone: KINDS[l.kind].tone,
            detail: lineDetail(l) || undefined,
          }))} />
        </CardContent>
      ) : null}
      {cut && onOlder ? <CardFooter><Button variant="secondary" size="sm" loading={loadingOlder} disabled={busy || loadingOlder} onClick={onOlder}>Show older lines</Button></CardFooter> : null}
    </Card>
  );
}
