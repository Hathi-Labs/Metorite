import type { ReactNode } from "react";

import {
  Alert, AlertDescription, AlertTitle, Badge, Button, Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle, Icon, Input, Textarea, Timeline,
} from "@cc/ui/blocks";

import {
  allows, draftOf, draftProblems, isProblem, lineCount, lineDetail, takes, workLines, type Action, type BoxId, type Boxes, type Check, type Person, type SurveyForm,
} from "./data";
import { Field, PlanFields, StoredFile, errorProps } from "./editor";
import { KINDS, isLate, isLive, isOpen, lateText, nearDay, nextStep, plural, statusOf, surveyReport, whenText, type BadgeTone, type Standing } from "./surveying";
import { AnswerRow, ReadingRow, WorkCard, type WorkProps } from "./work";

/** The badges of a survey, in the one order of the app: what needs a look, then its status. */
export function badgesOf(v: Standing & { openProblems: number }, today: string): { label: string; tone: BadgeTone }[] {
  const status = statusOf(v.status);
  return [
    ...(isLate(v, today) ? [{ label: "Late", tone: "destructive" as const }] : []),
    ...(isOpen(v) && !v.surveyor ? [{ label: "No surveyor", tone: "warning" as const }] : []),
    ...(v.openProblems && v.status !== "cancelled" ? [{ label: plural(v.openProblems, "problem", "problems"), tone: "warning" as const }] : []),
    { label: status.label, tone: status.badge },
  ];
}

export type Panel = Exclude<BoxId, "work" | "solve">;

interface ViewProps extends Omit<WorkProps, "off" | "problems" | "onSave" | "onFinish"> {
  today: string;
  choices: readonly Person[];
  email: string;
  canWrite: boolean;
  block: string | null;
  panel: Panel | null;
  onPanel: (panel: Panel | null) => void;
  /** The action that the member tried to send, so its problems show. `item` names the item of a problem. */
  tried: { action: Action; item: string } | null;
  onSend: (action: Action, item?: string) => void;
  /** Reads the next older lines of the history. Left out when no more can load. */
  onOlder?: () => void;
  loadingOlder: boolean;
}

/** The page of one survey: why it came back, the site, the work or the review, and the history. The work comes early on a phone. */
export function SurveyView(props: ViewProps) {
  const { form, sample, today, tried, boxes, onSend } = props;
  const late = lateText(form, today);
  const working = isOpen(form);
  const off = props.busy || !!props.block || !props.canWrite;
  const problems = tried && (tried.action === "save" || tried.action === "finish") ? draftProblems(form, draftOf(boxes, tried.action, form)) : {};
  return (
    <div className="@container flex flex-col gap-4">
      {form.reason && !isLive(form) || form.status === "sent back" ? (
        <Alert icon="TriangleAlert" className="border-warning bg-warning/10">
          <div className="min-w-0">
            <AlertTitle>{form.status === "sent back" ? "Sent back. Do this first" : "Why it is cancelled"}</AlertTitle>
            <AlertDescription className="whitespace-pre-line break-words text-foreground">{form.reason}</AlertDescription>
          </div>
        </Alert>
      ) : null}
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <CardTitle className="break-words">{form.site || "No site yet"}</CardTitle>
              <CardDescription className="mt-1 break-words">
                {`${nearDay(form.day, today)}, ${form.surveyorName || form.surveyor || "nobody yet"}`}
                {late ? <span className="font-medium text-destructive">{` · ${late}`}</span> : null}
              </CardDescription>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {sample ? <Badge variant="outline">Sample</Badge> : null}
              {badgesOf(form, today).map((b) => <Badge key={b.label} variant={b.tone}>{b.label}</Badge>)}
            </div>
          </div>
        </CardHeader>
        <CardContent><Facts form={form} door={props.door} /></CardContent>
      </Card>
      {props.block ? <p className="flex items-start gap-2 text-sm text-muted-foreground"><Icon name="Lock" size={14} className="mt-0.5 shrink-0" /><span>{props.block}</span></p> : null}
      <div className="grid min-w-0 items-start gap-4 @[64rem]:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <div className="flex min-w-0 flex-col gap-4">
          {form.status === "in review" ? <ReviewCard {...props} off={off} /> : null}
          {form.status === "planned" ? (
            <Button variant="primary" icon="MapPin" className="h-12 w-full text-base" loading={props.busy} disabled={off || props.resting} onClick={() => onSend("start")}>Start the survey</Button>
          ) : null}
          {form.status === "planned" ? <p className="text-xs text-muted-foreground">Or answer an item. Your first save starts the survey too.</p> : null}
          {working ? <WorkCard {...props} off={off} problems={problems} onSave={() => onSend("save")} onFinish={() => onSend("finish")} /> : <StoredWork {...props} off={off} />}
        </div>
        <div className="flex min-w-0 flex-col gap-4">
          <PlanCard {...props} off={off} />
          {form.status === "in review" || form.status === "accepted" ? <ReportCard form={form} /> : null}
          {form.notes ? <Region title="Notes for the team"><CardContent><p className="whitespace-pre-line break-words text-sm text-foreground">{form.notes}</p></CardContent></Region> : null}
          <HistoryCard {...props} />
        </div>
      </div>
    </div>
  );
}

/** One card of the page, with its name for a screen reader. */
function Region(props: { title: string; label?: string; text?: string; className?: string; children: ReactNode }) {
  return (
    <Card role="region" aria-label={props.label ?? props.title} className={props.className}>
      <CardHeader><CardTitle>{props.title}</CardTitle>{props.text ? <CardDescription className="break-words">{props.text}</CardDescription> : null}</CardHeader>
      {props.children}
    </Card>
  );
}

/** Text that a press selects whole, so one more press copies it. The frame of an app opens no phone and no map. */
function Copyable({ label, text }: { label: string; text: string }) {
  return (
    <span tabIndex={0} role="textbox" aria-readonly aria-label={label} title="Press to select it, then copy it" onClick={(e) => { window.getSelection()?.selectAllChildren(e.currentTarget); }}
      className="cursor-text select-text whitespace-pre-line break-words rounded-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">{text}</span>
  );
}

/** What to find out, where, and who to ask for. The drawings stand here too, because the surveyor needs them first. */
function Facts({ form, door }: Pick<ViewProps, "form" | "door">) {
  // Each icon stays in an `icon:` pair. The frame loads only the icons that it finds in the text of the files.
  const row = ({ label, icon }: { label: string; icon: string }, text: string, copy = false) => (text ? (
    <div className="flex min-w-0 items-start gap-2.5">
      <Icon name={icon} size={16} className="mt-0.5 shrink-0 text-muted-foreground" />
      <div className="min-w-0"><p className="text-xs text-muted-foreground">{label}</p>{copy ? <Copyable label={label} text={text} /> : <p className="whitespace-pre-line break-words text-foreground">{text}</p>}</div>
    </div>
  ) : null);
  return (
    <div className="flex min-w-0 flex-col gap-3 text-sm">
      {row({ label: "What to find out", icon: "Search" }, form.brief)}
      <div className="grid min-w-0 grid-cols-2 gap-3 @[44rem]:grid-cols-4">
        {form.address ? <div className="col-span-2 min-w-0 @[44rem]:col-span-1">{row({ label: "Address", icon: "MapPin" }, form.address, true)}</div> : null}
        {row({ label: "Customer", icon: "Building2" }, form.customer)}
        {row({ label: "Contact", icon: "User" }, form.contact, true)}
        {row({ label: "Phone", icon: "Phone" }, form.phone, true)}
      </div>
      {form.id && form.files.length ? (
        <ul className="flex flex-col gap-2" aria-label="Drawings and papers">
          {form.files.map((f, i) => <li key={f.id ?? f.key} className="rounded-lg border border-border px-3 py-1.5"><StoredFile door={door} object="survey" record={form.id!} field="files" file={f.id!} label={`Drawing or paper ${i + 1}`} /></li>)}
        </ul>
      ) : null}
    </div>
  );
}

function NoteForm(props: ViewProps & { off: boolean; id: "back" | "cancel"; label: string; placeholder: string; hint: string; button: string }) {
  const { id, boxes, tried } = props;
  const error = tried?.action === id ? draftProblems(props.form, draftOf(boxes, id, props.form)).note : undefined;
  return (
    <div className="flex flex-col gap-3">
      <Field id="c-note" label={props.label} error={error} hint={props.hint}>
        <Textarea id="c-note" rows={3} value={boxes[id].note} placeholder={props.placeholder} onChange={(e) => { const { value } = e.target; props.onBoxes((b) => ({ ...b, [id]: { note: value } })); }} {...errorProps("c-note", error)} />
      </Field>
      <div className="flex flex-wrap justify-end gap-2">
        <Button variant="ghost" size="sm" onClick={() => props.onPanel(null)}>Close this form</Button>
        <Button variant="destructive" size="sm" loading={props.busy} disabled={props.off || props.resting} onClick={() => props.onSend(id)}>{props.button}</Button>
      </div>
    </div>
  );
}

const backForm = { id: "back" as const, label: "What the surveyor must do", placeholder: "Measure the north side again, and take a photo of the main board", hint: "The surveyor sees these words first.", button: "Send it back" };

/** The review of a finished survey. It says in true words what the app does not stop. */
function ReviewCard(props: ViewProps & { off: boolean }) {
  const { form, email, panel, onPanel, onSend, busy, off, resting } = props;
  const own = !!email && email === form.surveyor;
  return (
    <Region title="Review" text={`${["Finished", whenText(form.finishedAt)].filter(Boolean).join(" ")}. Check the work below, then decide.`}>
      <fieldset disabled={busy || !!props.block} className="m-0 min-w-0 border-0 p-0">
        <CardContent className="flex flex-col gap-3">
          <p className={own ? "text-sm text-warning" : "text-xs text-muted-foreground"}>
            {own ? "This is your own survey. The app does not stop you from accepting it, and the history shows that the surveyor accepted it." : "Each member who can use this app can accept a survey, also the surveyor. The history shows who did."}
          </p>
          {form.reason ? <p className="break-words text-sm text-foreground">{`It was sent back before: ${form.reason}`}</p> : null}
          {panel === "back" ? <NoteForm {...props} {...backForm} /> : (
            <div className="grid gap-2 @[32rem]:grid-cols-2">
              <Button variant="primary" icon="CircleCheck" className="h-11 w-full" loading={busy} disabled={off || resting} onClick={() => onSend("accept")}>Accept the survey</Button>
              <Button variant="secondary" icon="RotateCcw" className="h-11 w-full" onClick={() => onPanel("back")}>Send it back</Button>
            </div>
          )}
          {own && panel !== "back" ? <Button variant="ghost" size="sm" className="self-start" disabled={off || resting} onClick={() => onSend("take back")}>Take it back and go on with the work</Button> : null}
        </CardContent>
      </fieldset>
    </Region>
  );
}

/** The plan of a survey, what comes next, and the few other things that a member can do. */
function PlanCard(props: ViewProps & { off: boolean }) {
  const { form, sample, panel, onPanel, boxes, tried, busy, off } = props;
  const step = nextStep(form);
  const others: { id: Panel; label: string }[] = [
    ...(allows(form, "plan") ? [{ id: "plan" as const, label: form.status === "cancelled" ? "Plan it again" : form.surveyor ? "Change the plan" : "Choose the surveyor" }] : []),
    ...(form.status === "accepted" ? [{ id: "back" as const, label: "Send it back" }] : []),
    ...(allows(form, "cancel") ? [{ id: "cancel" as const, label: "Cancel the survey" }] : []),
  ];
  // The review has its own steps.
  if (!others.length) return null;
  const shown = panel && takes(form, panel) && others.some((o) => o.id === panel) ? panel : null;
  const draft = draftOf(boxes, "plan", form);
  const problems = tried?.action === "plan" ? draftProblems(form, draft) : {};
  return (
    <Region label="Plan" title={shown ? others.find((o) => o.id === shown)!.label : step ? "Next step" : statusOf(form.status).label}
      text={shown === "plan" ? "The history keeps the plan of before." : step || (form.status === "accepted" ? "Nothing is left to do." : "Nothing is left to do. You can plan it again.")}>
      <fieldset disabled={busy || !!props.block} className="m-0 min-w-0 border-0 p-0">
        <CardContent className="flex flex-col gap-3">
          {shown === "plan" ? (
            <div className="flex flex-col gap-3">
              <PlanFields id="c" day={draft.day} surveyor={draft.surveyor} choices={props.choices} today={props.today} disabled={busy || !!props.block} dayError={problems.day} surveyorError={problems.surveyor}
                dayHint={isLive(form) ? undefined : `It was planned for ${nearDay(form.day, props.today)}`} onChange={(c) => props.onBoxes((b) => ({ ...b, plan: { ...b.plan, ...c } }))} />
              <Field id="c-why" label="Note" error={problems.note} hint="Optional. Such as who asked for the change.">
                <Input id="c-why" value={boxes.plan.note} autoComplete="off" onChange={(e) => { const { value } = e.target; props.onBoxes((b) => ({ ...b, plan: { ...b.plan, note: value } })); }} {...errorProps("c-why", problems.note)} />
              </Field>
              {problems.same ? <p role="alert" className="text-xs text-destructive">{problems.same}</p> : null}
              <div className="flex flex-wrap justify-end gap-2">
                <Button variant="ghost" size="sm" onClick={() => onPanel(null)}>Close this form</Button>
                <Button variant="primary" size="sm" icon="Check" loading={busy} disabled={off || props.resting} onClick={() => props.onSend("plan")}>Save the plan</Button>
              </div>
            </div>
          ) : shown === "back" ? <NoteForm {...props} {...backForm} />
            : shown === "cancel" ? <NoteForm {...props} id="cancel" label="Why it is cancelled" placeholder="The customer chose another site" hint="The survey keeps its work. You can plan it again later." button="Cancel the survey" />
              : <div className="flex flex-wrap gap-2">{others.map((o) => <Button key={o.id} variant="secondary" size="sm" onClick={() => onPanel(o.id)}>{o.label}</Button>)}</div>}
          {sample ? <p className="text-xs text-muted-foreground">On a sample, a change shows on this page only.</p> : null}
        </CardContent>
      </fieldset>
    </Region>
  );
}

/** The work of a survey that is finished or cancelled: the problems first, then the checklist, the measurements and the photos. */
function StoredWork(props: ViewProps & { off: boolean }) {
  const { form, door, boxes } = props;
  const mine = workLines(form, boxes);
  const problems = form.checks.filter((c) => c.answer === "problem");
  const rest = form.checks.filter((c) => c.answer !== "problem");
  const shots = (c: Check): ReactNode => {
    const list = form.photos.filter((p) => p.item === c.id);
    return list.length ? <div className="flex flex-col gap-1">{list.map((p) => <StoredFile key={p.id} door={door} object="survey_photo" record={p.id} field="photo" file={p.file} label={p.label || "Photo"} />)}</div> : null;
  };
  const free = form.photos.filter((p) => !form.checks.some((c) => c.id === p.item));
  const card = (title: string, count: number, list: ReactNode) => (count ? (
    <Region label={title} title={`${title} (${count})`}><CardContent><ul className="flex flex-col gap-2" aria-label={title}>{list}</ul></CardContent></Region>
  ) : null);
  const none = [problems.length ? "" : "No problem was found.", form.readings.length ? "" : "Nothing was measured.", form.photos.length ? "" : "There is no photo."].filter(Boolean).join(" ");
  const shown = (c: Check) => ({ label: c.label, answer: c.answer, note: c.note, stored: c });
  return (
    <>
      {mine.length ? (
        <Region title="Not saved" className="border-warning" text="You entered this, and the survey takes no work now. It stays here until you leave or reload the page. Copy it, or save it when the survey is open again.">
          <CardContent><Textarea readOnly rows={Math.min(12, mine.length + 1)} aria-label="Work that is not saved" value={mine.join("\n")} onFocus={(e) => e.currentTarget.select()} /></CardContent>
        </Region>
      ) : null}
      {none ? <p className="text-sm text-muted-foreground">{none}</p> : null}
      {card("Problems", problems.length, problems.map((c) => <li key={c.id}><AnswerRow item={shown(c)} more={<>{shots(c)}<Solve {...props} check={c} /></>} /></li>))}
      {card("Checklist", rest.length, rest.map((c) => <li key={c.id}><AnswerRow item={shown(c)} more={shots(c)} /></li>))}
      {card("Measurements", form.readings.length, form.readings.map((r) => <li key={r.id}><ReadingRow reading={r} /></li>))}
      {card("Photos with no item", free.length, free.map((p, i) => <li key={p.id} className="rounded-lg border border-border px-3 py-1.5"><StoredFile door={door} object="survey_photo" record={p.id} field="photo" file={p.file} label={p.label || `Photo ${i + 1}`} detail={[p.by, whenText(p.at)].filter(Boolean).join(", ")} /></li>))}
    </>
  );
}

function Solve(props: ViewProps & { off: boolean; check: Check }) {
  const { form, check: c, boxes, onBoxes, onSend, tried, off, busy } = props;
  if (!takes(form, "solve")) return null;
  if (!isProblem(c)) return <Button variant="ghost" size="sm" className="self-start" disabled={off || props.resting} aria-label={`Open this problem again: ${c.label}`} onClick={() => onSend("open", c.id)}>It is not solved</Button>;
  const id = `solve-${c.id}`;
  const error = tried?.action === "solve" && tried.item === c.id ? draftProblems(form, draftOf(boxes, "solve", form, c.id))[id] : undefined;
  return (
    <fieldset disabled={busy || !!props.block} className="m-0 flex min-w-0 flex-col gap-1.5 border-0 p-0">
      <div className="flex min-w-0 gap-2">
        <Input id={id} aria-label={`How was it solved: ${c.label}`} value={boxes.solve[c.id] ?? ""} autoComplete="off" placeholder="How was it solved?" onChange={(e) => { const { value } = e.target; onBoxes((b) => ({ ...b, solve: { ...b.solve, [c.id]: value } })); }} {...errorProps(id, error)} />
        <Button variant="secondary" className="shrink-0" aria-label={`Mark as solved: ${c.label}`} loading={busy} disabled={off || props.resting} onClick={() => onSend("solve", c.id)}>Solved</Button>
      </div>
      {error ? <p id={`${id}-error`} className="text-xs text-destructive">{error}</p> : null}
    </fieldset>
  );
}

function ReportCard({ form }: Pick<ViewProps, "form">) {
  const text = surveyReport(form);
  return (
    <Region title="Text of the report" text="Copy it into your own mail or message. The app sends nothing.">
      <CardContent className="flex flex-col gap-2">
        <Textarea readOnly rows={Math.min(16, Math.max(8, text.split("\n").length + 1))} aria-label="Text of the report" value={text} onFocus={(e) => e.currentTarget.select()} />
        <p className="text-xs text-muted-foreground">It leaves out the photos, the notes for the team and the email of each member. Read it before you send it.</p>
      </CardContent>
    </Region>
  );
}

function HistoryCard({ form, busy, onOlder, loadingOlder }: ViewProps) {
  const shown = form.lines.length;
  const count = lineCount(form);
  const cut = count > shown;
  return (
    <Region title="History" text={!count ? "No line yet." : cut ? `The newest ${shown.toLocaleString("en-IN")} of ${plural(count, "line", "lines")} show.` : `${plural(shown, "line", "lines")}${shown === 1 ? "." : ", the newest first."}`}>
      {shown ? (
        <CardContent>
          <Timeline items={form.lines.map((l) => ({
            id: l.key, who: KINDS[l.kind].label, when: [whenText(l.savedAt), l.author || "A member"].filter(Boolean).join(" · "), icon: KINDS[l.kind].icon, tone: KINDS[l.kind].tone, detail: lineDetail(l) || undefined,
          }))} />
        </CardContent>
      ) : null}
      {cut && onOlder ? <CardFooter><Button variant="secondary" size="sm" loading={loadingOlder} disabled={busy || loadingOlder} onClick={onOlder}>Show older lines</Button></CardFooter> : null}
    </Region>
  );
}
