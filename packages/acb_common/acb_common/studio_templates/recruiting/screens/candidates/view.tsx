import { useEffect, useState } from "react";

import {
  Alert, AlertDescription, AlertTitle, Badge, Button, Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle, FileView, Icon,
  Input, Label, Select, SelectContent, SelectItem, SelectTrigger, SelectValue, Separator, Textarea, formatMoney,
} from "@cc/ui/blocks";
import type { StudioDataDoor } from "@cc/ui/blocks";

import {
  averageOf, emptyNote, interviewsOf, isMine, noteProblems, offerDraftOf, offerOf, offerProblems, openingName, reasonProblem, rejectionOf,
  type CandidateForm, type CandidateRow, type FileItem, type NoteDraft, type OfferDraft, type OpeningForm, type OpeningRow, type Part, type Person,
} from "./data";
import { Field, OwnerPicker, errorProps, plural } from "./editor";
import {
  OPENING_STATUSES, RECOMMENDATIONS, SCORES, STAGES, dayText, daysInStage, daysText, isActive, isDay, isStuck, isoDay, nextStage,
  openingStatusOf, recommendationOf, seatsText, sourceLabel, stageOf, stageText, type OpeningStatus, type Recommendation, type Stage,
} from "./hiring";

/** The words where a member can expect a mail: the app sends none. */
export const NO_MAIL_OFFER = "This app sends no mail and no message. Send the offer from your own mail, and record it here, so the team knows what you offered.";
export const NO_MAIL_REJECT = "This app sends no mail and no message. Tell the candidate from your own mail or phone.";

/** The two forms of a step that needs more words. */
export type Panel = "offer" | "reject" | null;

export const rupees = (paise: number) => formatMoney({ minor: paise, currency: "INR" }, { compact: false });

/** Tells the page that this part holds typed text, and that it holds none when it closes. */
function useDraft(part: Part, typed: boolean, onDraft: (part: Part, typed: boolean) => void) {
  useEffect(() => { onDraft(part, typed); }, [part, typed, onDraft]);
  useEffect(() => () => onDraft(part, false), [part, onDraft]);
}

interface CandidateProps {
  form: CandidateForm;
  opening: OpeningRow | null;
  seats: { hired: number; full: boolean };
  sample: boolean;
  now: number;
  door: StudioDataDoor;
  me: { name: string; email: string };
  choices: readonly Person[];
  busy: boolean;
  /** False when the page has sent its changes. */
  canWrite: boolean;
  /** Why the viewer may not write, or null. */
  block: string | null;
  panel: Panel;
  /** Changes after each new note and each fresh read, so the note box starts empty. */
  version: number;
  onPanel: (p: Panel) => void;
  onMove: (to: Stage) => void;
  onOwner: (p: Person | null) => void;
  onNote: (d: NoteDraft) => void;
  onOffer: (d: OfferDraft) => void;
  onReject: (reason: string) => void;
  onOpening: (id: string) => void;
  onDraft: (part: Part, typed: boolean) => void;
}

/** One fact of a record, with its label. */
function Fact({ label, value, hint, strong }: { label: string; value: string; hint?: string; strong?: boolean }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className={strong ? "break-words font-medium text-destructive" : "break-words text-foreground"}>{value}</dd>
      {hint ? <dd className="text-xs text-muted-foreground">{hint}</dd> : null}
    </div>
  );
}

/** The page of one candidate: who, how far, the next step, the interviews, the offer and the resume. */
export function CandidateView(props: CandidateProps) {
  const { form, opening, now, seats } = props;
  const stage = stageOf(form.stage);
  const stuck = isStuck(form, now);
  const days = daysInStage(form.stageSince, now);
  const rejection = rejectionOf(form);
  return (
    <div className="@container flex flex-col gap-4">
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <CardTitle>{form.name || "No name yet"}</CardTitle>
              <CardDescription className="mt-1">{[opening ? openingName(opening) : form.opening ? "Opening not found" : "No opening", sourceLabel(form.source)].filter(Boolean).join(" · ")}</CardDescription>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {props.sample ? <Badge variant="outline">Sample</Badge> : null}
              {stuck && days !== null ? <Badge variant="destructive">{[daysText(days), "in", stage.label].join(" ")}</Badge> : null}
              <Badge variant={stage.badge}>{stage.label}</Badge>
            </div>
          </div>
        </CardHeader>
        <CardContent>
          <dl className="grid grid-cols-1 gap-x-6 gap-y-3 text-sm @[32rem]:grid-cols-2 @[56rem]:grid-cols-4">
            <Fact label="Email" value={form.email || "No email"} />
            <Fact label="Phone" value={form.phone || "No phone"} />
            <Fact label="Owner" value={form.owner ? form.ownerName || form.owner : "Nobody yet"} />
            <Fact label="Time in the stage" value={stageText(form, now) || "Not known"} strong={stuck}
              hint={stuck && stage.limit !== null ? ["More than", daysText(stage.limit), "in", stage.label, "is long"].join(" ") : undefined} />
          </dl>
          {opening ? (
            <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
              <Button variant="text" size="sm" onClick={() => props.onOpening(opening.id)}>See the opening</Button>
              <span className="text-xs text-muted-foreground">{["Seats:", seatsText(opening.seats, seats.hired)].join(" ")}</span>
            </div>
          ) : null}
        </CardContent>
      </Card>

      {rejection ? (
        <Alert icon="UserX">
          <div className="min-w-0">
            <AlertTitle>{["Rejected on", dayText(rejection.day)].join(" ")}</AlertTitle>
            <AlertDescription>
              <span className="whitespace-pre-line break-words">{rejection.body}</span>
              <span className="mt-1 block text-xs">{["Written by", [rejection.author || "a member", ". Each member who can open this app can read the reason."].join("")].join(" ")}</span>
            </AlertDescription>
          </div>
        </Alert>
      ) : null}

      <StepCard {...props} />
      <OfferCard form={form} />
      <Interviews {...props} />
      <FilesCard title="Resume" empty="No resume is attached. Choose Edit to add one." object="candidate" field="resume" record={form.id} files={form.files} door={props.door} sample={props.sample} />
    </div>
  );
}

const MOVE_WORDS: Record<Stage, string> = {
  applied: "Move to Applied", screen: "Move to Screening", interview: "Move to Interview", offer: "Make an offer", hired: "Mark as hired", rejected: "Reject",
};

/** The next step of the candidate, the way out, and the owner. Each step is one write, and saves at once. */
function StepCard(props: CandidateProps) {
  const { form, busy, canWrite, block, me, choices, panel, opening, seats } = props;
  const off = busy || !canWrite || !!block;
  const next = nextStage(form.stage);
  const full = seats.full && form.stage !== "hired";
  // The email in the box of another owner. It lives here, so an open offer form does not drop it. It goes when the owner changes.
  const [ownerTyped, setOwnerTyped] = useState<string | undefined>(undefined);
  useEffect(() => setOwnerTyped(undefined), [form.owner]);
  useDraft("owner", !!ownerTyped?.trim(), props.onDraft);
  return (
    <Card role="region" aria-label="Next step">
      <CardHeader>
        <CardTitle>{next ? "Next step" : form.stage === "hired" ? "Hired" : "Rejected"}</CardTitle>
        <CardDescription>
          {props.sample
            ? "On a sample, a change shows on this page only."
            : form.stage === "hired" ? "This candidate takes one seat of the opening."
              : "Each step saves at once, as one change that you approve."}
        </CardDescription>
      </CardHeader>
      {block ? (
        <CardContent>
          <p className="flex items-start gap-2 text-sm text-muted-foreground">
            <Icon name="Lock" size={14} className="mt-0.5 shrink-0" />
            <span>{block}</span>
          </p>
        </CardContent>
      ) : null}
      {full && opening ? (
        <CardContent>
          <Alert icon="Users">
            <div className="min-w-0">
              <AlertTitle>The opening is full</AlertTitle>
              <AlertDescription>{[seatsText(opening.seats, seats.hired), ". One more hire goes over its seats. The app does not close the opening. You decide that on its page."].join("")}</AlertDescription>
            </div>
          </Alert>
        </CardContent>
      ) : null}
      {panel === "offer" ? <OfferForm {...props} /> : panel === "reject" ? <RejectForm {...props} /> : (
        <CardContent className={ownerTyped === undefined
          ? "grid gap-4 @[48rem]:grid-cols-[minmax(0,1fr)_16rem_16rem] @[48rem]:items-end"
          : "grid items-start gap-4 @[48rem]:grid-cols-[minmax(0,1fr)_16rem_16rem]"}>
          <div className="flex flex-wrap items-center gap-2">
            {next ? (
              <Button variant="primary" size="sm" icon={next === "hired" ? "Check" : "ArrowRight"} loading={busy} disabled={off}
                onClick={() => (next === "offer" ? props.onPanel("offer") : props.onMove(next))}>{MOVE_WORDS[next]}</Button>
            ) : null}
            {form.stage === "offer" ? <Button variant="secondary" size="sm" disabled={off} onClick={() => props.onPanel("offer")}>Change the offer</Button> : null}
            {form.stage !== "rejected" ? <Button variant="secondary" size="sm" disabled={off} onClick={() => props.onPanel("reject")}>Reject</Button> : null}
            {form.stage === "rejected" ? <span className="text-sm text-muted-foreground">Choose a stage to open this candidate again.</span> : null}
          </div>
          <div className="flex min-w-0 flex-col gap-1.5">
            <Label>Another stage</Label>
            <Select value={isActive(form.stage) && form.stage !== "offer" ? form.stage : ""} disabled={off} onValueChange={(v) => { if (v !== form.stage) props.onMove(v as Stage); }}>
              <SelectTrigger aria-label="Another stage"><SelectValue placeholder="Move back to" /></SelectTrigger>
              <SelectContent>
                {STAGES.filter((s) => ["applied", "screen", "interview"].includes(s.id)).map((s) => <SelectItem key={s.id} value={s.id}>{s.label}</SelectItem>)}
              </SelectContent>
            </Select>
          </div>
          <div className="flex min-w-0 flex-col gap-1.5">
            <div className="flex items-center justify-between gap-2">
              <Label>Owner</Label>
              {!isMine(form, me) && me.email ? (
                <Button variant="text" size="sm" disabled={off} onClick={() => props.onOwner({ email: me.email, name: me.name || me.email })}>Assign to me</Button>
              ) : null}
            </div>
            <OwnerPicker id="w-owner-email" value={form.owner} valueName={form.ownerName} choices={choices} disabled={off} pickLabel="Make the owner"
              typed={ownerTyped} onTyped={setOwnerTyped} onPick={(p) => { if (p?.email === form.owner) setOwnerTyped(undefined); else props.onOwner(p); }} />
          </div>
        </CardContent>
      )}
    </Card>
  );
}

function NoMail({ text }: { text: string }) {
  return (
    <Alert icon="MailX">
      <div className="min-w-0">
        <AlertTitle>The app sends nothing</AlertTitle>
        <AlertDescription>{text}</AlertDescription>
      </div>
    </Alert>
  );
}

/** The amount and the joining date of an offer. */
function OfferForm(props: CandidateProps) {
  const { form, busy, canWrite, now } = props;
  const today = isoDay(now);
  const [first] = useState(() => offerDraftOf(form));
  const [d, setD] = useState<OfferDraft>(first);
  const [tried, setTried] = useState(false);
  const problems = tried ? offerProblems(d, today) : {};
  useDraft("offer", JSON.stringify(d) !== JSON.stringify(first), props.onDraft);
  const set = (patch: Partial<OfferDraft>) => setD((x) => ({ ...x, ...patch }));
  return (
    <fieldset disabled={busy} className="m-0 min-w-0 border-0 p-0" aria-label="The offer">
      <CardContent className="flex flex-col gap-3">
        <NoMail text={NO_MAIL_OFFER} />
        <div className="grid gap-3 @[44rem]:grid-cols-2">
          <Field id="of-amount" label="Amount for a year (₹)" error={problems.amount}>
            <Input id="of-amount" inputMode="decimal" value={d.amount} placeholder="6,00,000" autoComplete="off" onChange={(e) => set({ amount: e.target.value })} {...errorProps("of-amount", problems.amount)} />
          </Field>
          <Field id="of-joins" label="Joining date" error={problems.joiningDate}>
            <Input id="of-joins" type="date" min={today} value={d.joiningDate} onChange={(e) => set({ joiningDate: e.target.value })} {...errorProps("of-joins", problems.joiningDate)} />
          </Field>
          <div className="@[44rem]:col-span-2">
            <Field id="of-note" label="Terms or a note" error={problems.note} hint="Optional. Each member who can open this app can read the offer. A list can show the joining date, but never the amount or the note.">
              <Textarea id="of-note" rows={2} value={d.note} onChange={(e) => set({ note: e.target.value })} {...errorProps("of-note", problems.note)} />
            </Field>
          </div>
        </div>
      </CardContent>
      <CardFooter className="flex flex-wrap items-center justify-end gap-2">
        <Button variant="ghost" size="sm" onClick={() => props.onPanel(null)}>Cancel</Button>
        <Button variant="primary" size="sm" icon="Check" loading={busy} disabled={busy || !canWrite}
          onClick={() => { setTried(true); if (!Object.keys(offerProblems(d, today)).length) props.onOffer(d); }}>
          {form.stage === "offer" ? "Record the new offer" : "Record the offer"}
        </Button>
      </CardFooter>
    </fieldset>
  );
}

/** The reason of a rejection. */
function RejectForm(props: CandidateProps) {
  const { busy, canWrite } = props;
  const [reason, setReason] = useState("");
  const [tried, setTried] = useState(false);
  const problem = tried ? reasonProblem(reason) ?? undefined : undefined;
  useDraft("reject", !!reason.trim(), props.onDraft);
  return (
    <fieldset disabled={busy} className="m-0 min-w-0 border-0 p-0" aria-label="The rejection">
      <CardContent className="flex flex-col gap-3">
        <NoMail text={NO_MAIL_REJECT} />
        <Field id="re-reason" label="Why" error={problem} hint="Each member who can open this app can read the reason. The lists do not show it.">
          <Textarea id="re-reason" rows={3} value={reason} placeholder="Write facts about the job, not about the person" onChange={(e) => setReason(e.target.value)} {...errorProps("re-reason", problem)} />
        </Field>
      </CardContent>
      <CardFooter className="flex flex-wrap items-center justify-end gap-2">
        <Button variant="ghost" size="sm" onClick={() => props.onPanel(null)}>Cancel</Button>
        <Button variant="destructive" size="sm" loading={busy} disabled={busy || !canWrite} onClick={() => { setTried(true); if (!reasonProblem(reason)) props.onReject(reason); }}>Reject the candidate</Button>
      </CardFooter>
    </fieldset>
  );
}

/** The newest offer of a candidate who has one now. An older offer of a candidate who went back does not show. */
function OfferCard({ form }: { form: CandidateForm }) {
  const offer = form.stage === "offer" || form.stage === "hired" ? offerOf(form) : null;
  if (!offer) return null;
  return (
    <Card>
      <CardHeader>
        <CardTitle>The offer</CardTitle>
        <CardDescription>{["Recorded on", dayText(offer.day), "by", [offer.author || "a member", "."].join("")].join(" ")}</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <dl className="grid grid-cols-1 gap-x-6 gap-y-3 text-sm @[32rem]:grid-cols-2">
          <Fact label="Amount for a year" value={offer.amount === null ? "Not known" : rupees(offer.amount)} />
          <Fact label="Joining date" value={dayText(form.joiningDate) || "Not known"} />
        </dl>
        {offer.body ? <p className="whitespace-pre-line break-words text-sm text-foreground">{offer.body}</p> : null}
      </CardContent>
    </Card>
  );
}

/** The interview notes with the average score, and the box to add one. */
function Interviews(props: CandidateProps) {
  const { form } = props;
  const notes = interviewsOf(form);
  const average = averageOf(form);
  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <CardTitle>Interview notes</CardTitle>
            <CardDescription className="mt-1">{notes.length ? "The first interview comes first. Each member who can open this app can read the notes and the scores. The lists do not show them." : "Nobody wrote a note yet. Add one after each interview. Each member who can open this app can read it."}</CardDescription>
          </div>
          {average !== null ? (
            <div className="flex items-baseline gap-2">
              <p className="text-2xl font-semibold tabular-nums text-foreground">{average.toFixed(1)}</p>
              <p className="text-xs text-muted-foreground">{["of 5, the average of", plural(notes.filter((n) => n.score !== null).length, "note", "notes")].join(" ")}</p>
            </div>
          ) : null}
        </div>
      </CardHeader>
      {notes.length ? (
        <CardContent>
          <ol className="flex flex-col gap-3" aria-label="Interview notes">
            {notes.map((n) => {
              const say = recommendationOf(n.recommendation);
              return (
                <li key={n.key} className="rounded-lg border border-border px-3 py-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="flex min-w-0 flex-wrap items-center gap-2 text-sm">
                      <span className="font-medium text-foreground">{n.interviewer || "No interviewer"}</span>
                      {n.score !== null ? <span className="tabular-nums text-foreground">{[n.score, "of 5"].join(" ")}</span> : null}
                      {say ? <Badge variant={say.badge}>{say.label}</Badge> : null}
                    </span>
                    <span className="text-xs text-muted-foreground">{dayText(n.day)}</span>
                  </div>
                  <p className="mt-1 whitespace-pre-line break-words text-sm text-foreground">{n.body}</p>
                  {n.author && n.author !== n.interviewer ? <p className="mt-1 text-xs text-muted-foreground">{["Added by", n.author].join(" ")}</p> : null}
                </li>
              );
            })}
          </ol>
        </CardContent>
      ) : null}
      <Separator />
      <NoteBox key={String(props.version)} {...props} />
    </Card>
  );
}

/** The box of one new interview note. It saves alone, with no save of the candidate. It starts empty after each save. */
function NoteBox(props: CandidateProps) {
  const { busy, canWrite, block, me, now } = props;
  const today = isoDay(now);
  const [first] = useState(() => emptyNote(today, me.name || me.email));
  const [d, setD] = useState<NoteDraft>(first);
  const [tried, setTried] = useState(false);
  const problems = tried ? noteProblems(d, today) : {};
  useDraft("note", JSON.stringify(d) !== JSON.stringify(first), props.onDraft);
  const set = (patch: Partial<NoteDraft>) => setD((x) => ({ ...x, ...patch }));
  const off = busy || !canWrite || !!block;
  return (
    <fieldset disabled={busy || !!block} className="m-0 min-w-0 border-0 p-0" aria-label="A new interview note">
      <CardContent className="grid gap-3 pt-4 @[32rem]:grid-cols-2 @[56rem]:grid-cols-4">
        <Field id="n-day" label="Day of the interview" error={problems.day}>
          <Input id="n-day" type="date" max={today} value={d.day} onChange={(e) => set({ day: e.target.value })} {...errorProps("n-day", problems.day)} />
        </Field>
        <Field id="n-by" label="Interviewer" error={problems.interviewer}>
          <Input id="n-by" value={d.interviewer} autoComplete="off" onChange={(e) => set({ interviewer: e.target.value })} {...errorProps("n-by", problems.interviewer)} />
        </Field>
        <Field id="n-score" label="Score" error={problems.score}>
          <Select value={d.score === null ? "" : String(d.score)} disabled={off} onValueChange={(v) => set({ score: Number(v) })}>
            <SelectTrigger aria-label="Score"><SelectValue placeholder="1 to 5" /></SelectTrigger>
            <SelectContent>{SCORES.map((s) => <SelectItem key={s.id} value={String(s.id)}>{s.label}</SelectItem>)}</SelectContent>
          </Select>
        </Field>
        <Field id="n-say" label="Recommendation" error={problems.recommendation}>
          <Select value={d.recommendation} disabled={off} onValueChange={(v) => set({ recommendation: v as Recommendation })}>
            <SelectTrigger aria-label="Recommendation"><SelectValue placeholder="Hire or not" /></SelectTrigger>
            <SelectContent>{RECOMMENDATIONS.map((r) => <SelectItem key={r.id} value={r.id}>{r.label}</SelectItem>)}</SelectContent>
          </Select>
        </Field>
        <div className="@[32rem]:col-span-2 @[56rem]:col-span-4">
          <Field id="n-body" label="What you learned" error={problems.body}>
            <Textarea id="n-body" rows={3} value={d.body} placeholder="What the candidate did and said about the work" onChange={(e) => set({ body: e.target.value })} {...errorProps("n-body", problems.body)} />
          </Field>
        </div>
      </CardContent>
      <CardFooter className="flex justify-end">
        <Button variant="primary" size="sm" icon="Plus" loading={busy} disabled={off}
          onClick={() => { setTried(true); if (!Object.keys(noteProblems(d, today)).length) props.onNote(d); }}>Add the note</Button>
      </CardFooter>
    </fieldset>
  );
}

/** The files of a saved record. Each one opens on a click, because each open reads the whole file. */
function FilesCard(props: { title: string; empty: string; object: string; field: string; record?: string; files: readonly FileItem[]; door: StudioDataDoor; sample: boolean }) {
  const { files, record, door } = props;
  const [shown, setShown] = useState<string | null>(null);
  if (props.sample) return null;
  return (
    <Card>
      <CardHeader>
        <CardTitle>{props.title}</CardTitle>
        {files.length ? null : <CardDescription>{props.empty}</CardDescription>}
      </CardHeader>
      {files.length ? (
        <CardContent>
          <ul className="flex flex-col gap-2" aria-label={props.title}>
            {files.map((f, i) => (
              <li key={f.key} className="flex min-w-0 flex-col gap-2 rounded-lg border border-border px-3 py-2">
                <div className="flex min-w-0 items-center gap-3">
                  <Icon name="Paperclip" size={16} className="shrink-0 text-muted-foreground" />
                  <span className="min-w-0 flex-1 truncate text-sm text-foreground">{f.name || ["File", i + 1].join(" ")}</span>
                  {f.id && record ? (
                    <Button variant="ghost" size="sm" aria-expanded={shown === f.key} onClick={() => setShown(shown === f.key ? null : f.key)}>{shown === f.key ? "Hide" : "Open"}</Button>
                  ) : null}
                </div>
                {shown === f.key && f.id && record ? <FileView door={door} object={props.object} record={record} field={props.field} value={{ id: f.id }} /> : null}
              </li>
            ))}
          </ul>
        </CardContent>
      ) : null}
    </Card>
  );
}

interface OpeningProps {
  form: OpeningForm;
  seats: { hired: number; active: number; full: boolean };
  candidates: readonly CandidateRow[];
  sample: boolean;
  now: number;
  door: StudioDataDoor;
  busy: boolean;
  canWrite: boolean;
  block: string | null;
  onStatus: (s: OpeningStatus) => void;
  onCandidate: (row: CandidateRow) => void;
  onAdd: () => void;
}

/** The page of one opening: its seats, its status in one step, and its candidates. */
export function OpeningView(props: OpeningProps) {
  const { form, seats, candidates, now } = props;
  const status = openingStatusOf(form.status);
  const total = Number(form.seats) || 0;
  const late = form.status === "open" && !seats.full && isDay(form.targetDate) && form.targetDate < isoDay(now);
  const off = props.busy || !props.canWrite || !!props.block;
  const order = (r: CandidateRow) => STAGES.findIndex((s) => s.id === r.stage);
  const list = [...candidates].sort((a, b) => order(a) - order(b) || a.name.localeCompare(b.name));
  return (
    <div className="@container flex flex-col gap-4">
      {seats.full ? (
        <Alert icon="Users">
          <div className="min-w-0">
            <AlertTitle>This opening is full</AlertTitle>
            <AlertDescription>
              {form.status === "closed"
                ? [seatsText(total, seats.hired), "."].join("")
                : [seatsText(total, seats.hired), ". The app does not close it. Change the status when you want no more candidates."].join("")}
            </AlertDescription>
          </div>
        </Alert>
      ) : null}
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <CardTitle>{form.title || "No title yet"}</CardTitle>
              <CardDescription className="mt-1">{[form.team, form.location].filter(Boolean).join(" · ") || "No team and no location"}</CardDescription>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {props.sample ? <Badge variant="outline">Sample</Badge> : null}
              {seats.full ? <Badge variant="default">Full</Badge> : null}
              <Badge variant={status.badge}>{status.label}</Badge>
            </div>
          </div>
        </CardHeader>
        <CardContent className="grid gap-4 @[48rem]:grid-cols-[minmax(0,1fr)_16rem] @[48rem]:items-end">
          <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-sm @[32rem]:grid-cols-3">
            <Fact label="Seats" value={seatsText(total, seats.hired)} />
            <Fact label="In progress" value={plural(seats.active, "candidate", "candidates")} />
            <Fact label="Fill by" value={dayText(form.targetDate) || "No day"} strong={late} hint={late ? "The day has passed" : undefined} />
          </dl>
          <div className="flex min-w-0 flex-col gap-1.5">
            <Label>Status</Label>
            <Select value={form.status} disabled={off} onValueChange={(v) => props.onStatus(v as OpeningStatus)}>
              <SelectTrigger aria-label="Status of the opening"><SelectValue /></SelectTrigger>
              <SelectContent>{OPENING_STATUSES.map((s) => <SelectItem key={s.id} value={s.id}>{s.label}</SelectItem>)}</SelectContent>
            </Select>
          </div>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <CardTitle>Candidates</CardTitle>
              <CardDescription className="mt-1">{list.length ? plural(list.length, "candidate", "candidates") + ", by stage." : "No candidate for this opening yet."}</CardDescription>
            </div>
            {props.sample || form.status === "closed" || props.block ? null : <Button variant="secondary" size="sm" icon="Plus" disabled={props.busy} onClick={props.onAdd}>Add a candidate</Button>}
          </div>
        </CardHeader>
        {list.length ? (
          <CardContent>
            <ul className="flex flex-col divide-y divide-border rounded-lg border border-border" aria-label="Candidates of the opening">
              {list.map((r) => (
                <li key={r.id}>
                  <button type="button" onClick={() => props.onCandidate(r)}
                    className="flex w-full items-center justify-between gap-3 px-3 py-2 text-left hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring">
                    <span className="flex min-w-0 flex-col">
                      <span className="truncate text-sm font-medium text-foreground">{r.name || "No name yet"}</span>
                      <span className={isStuck(r, now) ? "text-xs font-medium text-destructive" : "text-xs text-muted-foreground"}>{stageText(r, now)}</span>
                    </span>
                    <Badge variant={stageOf(r.stage).badge}>{stageOf(r.stage).label}</Badge>
                  </button>
                </li>
              ))}
            </ul>
          </CardContent>
        ) : null}
      </Card>
      <FilesCard title="Job description" empty="No file is attached. Choose Edit to add one." object="opening" field="files" record={form.id} files={form.files} door={props.door} sample={props.sample} />
    </div>
  );
}
