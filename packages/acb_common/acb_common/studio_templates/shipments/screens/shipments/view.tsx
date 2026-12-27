import { useState } from "react";

import {
  Alert, AlertDescription, AlertTitle, Badge, Button, Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle, FileView, Icon, Input, Select,
  SelectContent, SelectItem, SelectTrigger, SelectValue, Stepper, Tabs, Textarea, Timeline,
} from "@cc/ui/blocks";

import {
  ACTIONS, allows, draftOf, draftProblems, dueDay, lineCount, lineTitle, loadText, olderMove, proofNames, proofParts, type Action, type Boxes, type Draft, type FileItem, type ShipForm,
} from "./data";
import { Field, FileList, errorProps, type Pick, type PickField } from "./editor";
import {
  KINDS, MOVING_STAGES, boxTime, customerText, dueText, hasProblem, isDelivered, isDueToday, isLate, nextStage, nextStep, numberText, stageOf, trackOf, typedTime,
  whenText, type BadgeTone, type Stage, type Standing,
} from "./shipping";

/** The badges of a shipment, in the one order of the app: its stage, then what needs a look. */
export function badgesOf(s: Standing, today: string): { label: string; tone: BadgeTone }[] {
  const stage = stageOf(s.stage);
  return [
    ...(isLate(s, today) ? [{ label: "Late", tone: "destructive" as const }] : isDueToday(s, today) ? [{ label: "Due today", tone: "outline" as const }] : []),
    ...(hasProblem(s) ? [{ label: "Problem", tone: "warning" as const }] : []),
    { label: stage.label, tone: stage.badge },
  ];
}

interface ViewProps extends Pick {
  form: ShipForm;
  sample: boolean;
  /** The day of today, as `2026-12-21`. */
  today: string;
  now: number;
  busy: boolean;
  /** False when the page has sent its changes. */
  canWrite: boolean;
  /** Why the viewer may not write, or null. A viewer with no email writes nothing. */
  block: string | null;
  /** The action whose form shows. Null on a delivered shipment until the member picks one. */
  tab: Action | null;
  onTab: (tab: Action | null) => void;
  /** The text of each form. The screen owns it, so a change on one tab loses no text of another one. */
  boxes: Boxes;
  onBoxes: (change: (boxes: Boxes) => Boxes) => void;
  /** The action whose form the member tried to send, so its problems show. */
  tried: Action | null;
  onSend: (draft: Draft) => void;
  /** Reads the next older lines of the history. Left out when no more can load. */
  onOlder?: () => void;
  loadingOlder: boolean;
}

/** The page of one shipment: where it is, what to do next, its history, the text for the customer and its files. */
export function ShipView(props: ViewProps) {
  const { form, today, sample } = props;
  const late = isLate(form, today);
  const facts: [string, string][] = [
    ["Carrier", form.carrier || "No carrier yet"],
    ["Tracking number", form.tracking || "None yet"],
    ["Packages", loadText(form, numberText) || "Not set"],
    ["Last place", form.lastPlace || "Not known yet"],
    ["Booked by", form.addedBy || "A member"],
  ];
  const track = trackOf(form.stage, form.lines);
  const done = isDelivered(form);
  return (
    <div className="@container flex flex-col gap-4">
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <CardTitle className="break-words">{form.customer || "No customer yet"}</CardTitle>
              <CardDescription className="mt-1 break-words">{[form.origin || "Unknown", "to", form.destination || "unknown"].join(" ")}</CardDescription>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {sample ? <Badge variant="outline">Sample</Badge> : null}
              {badgesOf(form, today).map((b) => <Badge key={b.label} variant={b.tone}>{b.label}</Badge>)}
            </div>
          </div>
        </CardHeader>
        <CardContent className="flex flex-col gap-5">
          {/* A place after the last step marks each step as done. */}
          <Stepper steps={track.steps.map((s, i) => ({ id: s.id, label: s.label, description: s.day || (i > track.at ? "Not yet" : "No day") }))} current={done ? track.steps.length : track.at} />
          <div className="flex flex-col gap-4 @[48rem]:flex-row @[48rem]:items-start @[48rem]:gap-8">
            <div className="flex min-w-0 shrink-0 flex-col gap-1">
              <p className="text-xs text-muted-foreground">{done ? "Delivered to" : "Due"}</p>
              <p className={late ? "break-words text-2xl font-semibold text-destructive" : "break-words text-2xl font-semibold text-foreground"}>
                {done ? form.receiver || "Nobody named" : dueText(form, today).replace(/^Due (.)/, (_, first: string) => first.toUpperCase())}
              </p>
              <p className="text-xs text-muted-foreground">
                {done ? [whenText(form.deliveredAt), ["was due", dueDay(form.due)].join(" ")].filter(Boolean).join(", ") : late ? ["It was due on", dueDay(form.due)].join(" ") : dueText(form, today) === ["Due", dueDay(form.due)].join(" ") ? "" : dueDay(form.due)}
              </p>
            </div>
            <dl className="grid min-w-0 flex-1 grid-cols-2 gap-x-6 gap-y-3 text-sm @[64rem]:grid-cols-3">
              {facts.map(([label, text]) => (
                <div key={label} className="min-w-0">
                  <dt className="text-xs text-muted-foreground">{label}</dt>
                  <dd className="break-words text-foreground">{text}</dd>
                </div>
              ))}
            </dl>
          </div>
        </CardContent>
      </Card>

      {hasProblem(form) ? (
        <Alert icon="TriangleAlert" className="border-warning bg-warning/10">
          <div className="min-w-0">
            <AlertTitle>{form.problemAt ? ["This problem is open since", whenText(form.problemAt)].join(" ") : "This problem is open"}</AlertTitle>
            <AlertDescription className="whitespace-pre-line break-words">{form.problem}</AlertDescription>
          </div>
        </Alert>
      ) : null}

      {props.block ? (
        <p className="flex items-start gap-2 text-sm text-muted-foreground">
          <Icon name="Lock" size={14} className="mt-0.5 shrink-0" />
          <span>{props.block}</span>
        </p>
      ) : null}

      <div className="grid min-w-0 items-start gap-4 @[64rem]:grid-cols-2">
        <div className="flex min-w-0 flex-col gap-4">
          <ChangeCard {...props} />
          <CustomerCard form={form} today={today} />
          {form.notes ? (
            <Card>
              <CardHeader><CardTitle>Notes</CardTitle></CardHeader>
              <CardContent><p className="whitespace-pre-line break-words text-sm text-foreground">{form.notes}</p></CardContent>
            </Card>
          ) : null}
          <FilesCard {...props} />
        </div>
        <HistoryCard {...props} />
      </div>
    </div>
  );
}

/** The words of each action: its box for words, and its button. The move names its stage, so its button is made on the page. */
const FORMS: Record<Action, { note: string; placeholder: string; optional: boolean; button: string }> = {
  move: { note: "Note", placeholder: "Loaded on the night truck", optional: true, button: "Move on" },
  update: { note: "Note", placeholder: "The driver waits for a new truck", optional: true, button: "Save the update" },
  problem: { note: "What is wrong", placeholder: "The truck broke down near Vapi", optional: false, button: "Report the problem" },
  solve: { note: "How you solved it", placeholder: "Another truck took the boxes", optional: false, button: "Mark as solved" },
  deliver: { note: "Note", placeholder: "Left at the front desk", optional: true, button: "Mark as delivered" },
  reopen: { note: "Why you open it again", placeholder: "It went to the wrong shop", optional: false, button: "Open it again" },
};

/** Move on, Update, Problem and Deliver, or what is left on a delivered shipment. Each one is one write with its line of the history. */
function ChangeCard(props: ViewProps) {
  const { form, today, now, sample, busy, block, canWrite, tab, onTab, boxes, onBoxes, tried } = props;
  const tabs = (["move", "update", "problem", "solve", "deliver", "reopen"] as const).filter((a) => allows(form, a));
  const off = busy || !!block;
  const action = tab && allows(form, tab) ? tab : null;
  const step = nextStep(form, today);
  return (
    <Card role="region" aria-label="Next step">
      <CardHeader>
        <CardTitle>{step ? "Next step" : "Delivered"}</CardTitle>
        <CardDescription className="break-words">{step || "Nothing is left to do."}</CardDescription>
      </CardHeader>
      <fieldset disabled={off} className="m-0 min-w-0 border-0 p-0">
        <CardContent className="flex flex-col gap-3">
          {isDelivered(form) ? (
            <div className="flex flex-wrap gap-2">
              {tabs.map((a) => (
                <Button key={a} variant={action === a ? "primary" : "secondary"} size="sm" aria-expanded={action === a} onClick={() => onTab(action === a ? null : a)}>
                  {a === "problem" ? "Report a problem" : a === "solve" ? "Solve the problem" : "Open it again"}
                </Button>
              ))}
            </div>
          ) : (
            <Tabs variant="segmented" chrome="inline" dense activeTab={action ?? "move"} onTabChange={(id) => onTab(id as Action)} tabs={tabs.map((a) => ({ id: a, label: ACTIONS[a] }))} />
          )}
          {action ? (
            <ActionForm key={action} {...props} action={action} draft={draftOf(boxes, action, form)} />
          ) : null}
          {sample ? <p className="text-xs text-muted-foreground">On a sample, a change shows on this page only.</p> : null}
        </CardContent>
        {action ? <SendButton {...props} off={off || !canWrite} now={now} draft={draftOf(boxes, action, form)} showProblems={tried === action} onBoxes={onBoxes} /> : null}
      </fieldset>
    </Card>
  );
}

function SendButton(props: ViewProps & { off: boolean; draft: Draft; showProblems: boolean }) {
  const { draft, form, busy, off, picking } = props;
  const label = draft.action === "move" && draft.stage !== form.stage ? ["Move to", stageOf(draft.stage).label].join(" ") : FORMS[draft.action].button;
  // A delivery waits for its proof, so it never goes without the file that the member added.
  const waits = draft.action === "deliver" && !!picking;
  return (
    <CardFooter className="flex flex-wrap items-center justify-end gap-2">
      {waits ? <span role="status" className="text-xs text-muted-foreground">Waiting for the file</span> : null}
      <Button variant="primary" size="sm" icon="Check" loading={busy} disabled={off || waits} onClick={() => props.onSend(draft)}>{label}</Button>
    </CardFooter>
  );
}

function ActionForm(props: ViewProps & { action: Action; draft: Draft }) {
  const { form, sample, now, busy, block, boxes, onBoxes, action, draft } = props;
  const found = draftProblems(form, draft, now);
  const problems = props.tried === action ? found : {};
  const words = FORMS[action];
  const set = <A extends Action>(a: A, change: Partial<Boxes[A]>) => onBoxes((b) => ({ ...b, [a]: { ...b[a], ...change } }));
  // A time in the future shows at once, because the member can act on it before the send.
  const whenError = problems.when ?? (draft.when && typedTime(draft.when) !== null ? found.when : undefined);
  // The day that it has already shows at once too, such as after another member entered it first.
  const dueError = problems.due ?? (draft.due ? found.due : undefined);
  const older = olderMove(form, draft);
  const olderPlace = older.includes("The last place stays");
  const stageBox = action === "move" || action === "reopen";
  const next = nextStage(form.stage);
  const chosen = action === "reopen" ? boxes.reopen.stage : boxes.move.stage ?? next ?? "";
  return (
    <div className="flex flex-col gap-3">
      <div className="grid gap-3 @[32rem]:grid-cols-2">
        {stageBox ? (
          <Field id="c-stage" label={action === "move" ? "New stage" : "Back to the stage"} error={problems.stage ?? (chosen === form.stage ? ["It is", stageOf(form.stage).label, "now. Choose another stage."].join(" ") : undefined)}
            hint={action === "move" && chosen && chosen === next ? "The next stage. You can choose another one." : undefined}>
            <Select value={chosen} disabled={busy || !!block} onValueChange={(v) => (action === "move" ? set("move", { stage: v as Stage }) : set("reopen", { stage: v as Stage }))}>
              <SelectTrigger aria-label={action === "move" ? "New stage" : "Back to the stage"}><SelectValue placeholder="Choose a stage" /></SelectTrigger>
              <SelectContent>
                {MOVING_STAGES.map((s) => <SelectItem key={s.id} value={s.id} disabled={s.id === form.stage}>{s.id === form.stage ? [s.label, "(now)"].join(" ") : s.label}</SelectItem>)}
              </SelectContent>
            </Select>
          </Field>
        ) : null}
        {action === "move" ? (
          <Field id="c-place" label="Place" error={problems.place} hint={olderPlace ? "Optional. The history holds it, and the text for the customer does not." : "Optional. The text for the customer names it."}>
            <Input id="c-place" autoComplete="off" value={boxes.move.place} onChange={(e) => set("move", { place: e.target.value })} placeholder="Aurangabad hub" {...errorProps("c-place", problems.place)} />
          </Field>
        ) : null}
        {action === "update" ? (
          <>
            <Field id="c-place" label="Place" error={problems.place} hint="Optional. Where it is now.">
              <Input id="c-place" autoComplete="off" value={boxes.update.place} onChange={(e) => set("update", { place: e.target.value })} placeholder="Vapi" {...errorProps("c-place", problems.place)} />
            </Field>
            <Field id="c-due" label="New delivery day" error={dueError}
              hint={draft.due && draft.due < props.today ? "This day is past, so the shipment still shows as late." : form.due ? ["Optional. It is due on ", dueDay(form.due), " now."].join("") : "Optional. It has no due date yet."}>
              <Input id="c-due" type="date" value={boxes.update.due} onChange={(e) => set("update", { due: e.target.value })} {...errorProps("c-due", dueError)} />
            </Field>
          </>
        ) : null}
        {action === "deliver" ? (
          <Field id="c-receiver" label="Received by" error={problems.receiver} hint="The name of the person who took it.">
            <Input id="c-receiver" autoComplete="off" value={boxes.deliver.receiver} onChange={(e) => set("deliver", { receiver: e.target.value })} placeholder="Farah Shaikh" {...errorProps("c-receiver", problems.receiver)} />
          </Field>
        ) : null}
      </div>
      <Field id="c-note" label={words.note} error={problems.note} hint={words.optional ? "Optional." : undefined}>
        <Textarea id="c-note" rows={2} value={draft.note} onChange={(e) => set(action, { note: e.target.value })} placeholder={words.placeholder} {...errorProps("c-note", problems.note)} />
      </Field>
      {action === "move" || action === "deliver" ? (
        draft.when === null ? (
          <div className="flex flex-wrap items-center gap-2 text-sm text-foreground">
            <span>Time: now</span>
            <Button variant="ghost" size="sm" icon="Clock" onClick={() => set(action, { when: boxTime(now) })}>It happened earlier</Button>
          </div>
        ) : (
          <Field id="c-when" label="Happened at" error={whenError} hint={older || undefined}>
            <div className="flex flex-wrap items-center gap-2">
              <Input id="c-when" type="datetime-local" className="w-auto" max={boxTime(now)} value={draft.when} onChange={(e) => set(action, { when: e.target.value })} {...errorProps("c-when", whenError)} />
              <Button variant="ghost" size="sm" onClick={() => set(action, { when: null })}>Use the time now</Button>
            </div>
          </Field>
        )
      ) : null}
      {action === "deliver" ? (
        sample ? <p className="text-xs text-muted-foreground">A sample takes no file. On your own shipment you can add a photo or the signed paper here.</p> : (
          <FileList {...props} field="proof" label="Proof of delivery" one="Proof" add="Add a photo or a signed paper" files={boxes.deliver.proof} others={form.proof.length}
            none="Optional. You can also add it later." onRemove={(key) => set("deliver", { proof: boxes.deliver.proof.filter((f) => f.key !== key) })} />
        )
      ) : null}
      {found.proof ? <p role="alert" className="text-xs text-destructive">{found.proof}</p> : null}
      {action === "deliver" && form.proof.length ? (
        <p className="text-xs text-muted-foreground">The proof of an earlier delivery stays, and it does not count as the proof of this one.</p>
      ) : null}
      {action === "update" ? <p className="text-xs text-muted-foreground">The stage stays as it is. The text for the customer uses the new place and the new day.</p> : null}
      {action === "problem" ? <p className="text-xs text-muted-foreground">The stage stays as it is, and the shipment can still move.</p> : null}
      {action === "reopen" ? (
        <p className="text-xs text-muted-foreground">
          {["The name of the receiver stays in the history only.", form.proof.length ? "The proof stays, as the proof of an earlier delivery." : ""].filter(Boolean).join(" ")}
        </p>
      ) : null}
    </div>
  );
}

/** One to three sentences for the customer, in a box that the member selects and copies. */
function CustomerCard({ form, today }: { form: ShipForm; today: string }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Text for the customer</CardTitle>
        <CardDescription>Copy it into your own mail or message. The app sends nothing.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-2">
        <Textarea readOnly rows={5} aria-label="Text for the customer" value={customerText(form, today)} onFocus={(e) => e.currentTarget.select()} />
        <p className="text-xs text-muted-foreground">
          {hasProblem(form) ? "It leaves out the open problem and your notes. Tell the customer about the problem yourself." : "It holds no notes and no names of your team."}
        </p>
      </CardContent>
    </Card>
  );
}

/** Each change of the shipment, the newest first. */
function HistoryCard({ form, busy, onOlder, loadingOlder }: ViewProps) {
  const shown = form.lines.length;
  const count = lineCount(form);
  const cut = count > shown;
  return (
    <Card role="region" aria-label="History">
      <CardHeader>
        <CardTitle>History</CardTitle>
        <CardDescription>
          {!shown && !cut ? "No line yet." : cut ? ["The newest", numberText(shown), "of", numberText(count), "lines show."].join(" ")
            : [numberText(shown), shown === 1 ? "line." : "lines, the newest first."].join(" ")}
        </CardDescription>
      </CardHeader>
      {shown ? (
        <CardContent>
          <Timeline items={form.lines.map((l) => ({
            id: l.key, who: lineTitle(l), what: l.kind === "updated" ? undefined : l.place, when: [whenText(l.happenedAt), l.author || "A member"].filter(Boolean).join(" · "),
            icon: KINDS[l.kind].icon, tone: KINDS[l.kind].tone, detail: l.note || undefined,
          }))} />
        </CardContent>
      ) : null}
      {cut && onOlder ? (
        <CardFooter>
          <Button variant="secondary" size="sm" loading={loadingOlder} disabled={busy || loadingOlder} onClick={onOlder}>Show older lines</Button>
        </CardFooter>
      ) : null}
    </Card>
  );
}

/** The proof and the documents of a saved shipment. Each file opens on a click, because each open reads the whole file. */
function FilesCard({ form, door, sample }: ViewProps) {
  const [shown, setShown] = useState<string | null>(null);
  const done = isDelivered(form);
  const proof = proofParts(form);
  const names = proofNames(form);
  if (!done && !form.files.length && !proof.earlier.length) return null;
  const list = (field: PickField, label: string, one: string, files: readonly FileItem[]) => (
    <ul className="flex flex-col gap-2" aria-label={label}>
      {files.map((f, i) => (
        <li key={f.key} className="flex min-w-0 flex-col gap-2 rounded-lg border border-border px-3 py-2">
          <div className="flex min-w-0 items-center gap-3">
            <Icon name="Paperclip" size={16} className="shrink-0 text-muted-foreground" />
            <span className="min-w-0 flex-1 truncate text-sm text-foreground">{f.name || (field === "proof" ? names[form.proof.indexOf(f)] : [one, i + 1].join(" "))}</span>
            <Button variant="ghost" size="sm" aria-expanded={shown === f.key} onClick={() => setShown(shown === f.key ? null : f.key)}>{shown === f.key ? "Hide" : "Open"}</Button>
          </div>
          {shown === f.key && f.id && form.id ? <FileView door={door} object="shipment" record={form.id} field={field} value={{ id: f.id }} /> : null}
        </li>
      ))}
    </ul>
  );
  return (
    <Card>
      <CardHeader><CardTitle>{done || proof.earlier.length ? "Proof and documents" : "Documents"}</CardTitle></CardHeader>
      <CardContent className="flex flex-col gap-4">
        {done ? (
          <div className="flex flex-col gap-2">
            <p className="text-sm font-medium text-foreground">Proof of delivery</p>
            {proof.now.length ? list("proof", "Proof of delivery", "Proof", proof.now) : (
              <p className="flex items-start gap-2 text-sm text-muted-foreground">
                <Icon name="TriangleAlert" size={14} className="mt-0.5 shrink-0 text-warning" />
                <span>{sample ? "No proof. A sample takes no file." : proof.earlier.length ? "No proof of this delivery yet. Add a photo or the signed paper with Edit." : "No proof yet. Add a photo or the signed paper with Edit."}</span>
              </p>
            )}
          </div>
        ) : null}
        {proof.earlier.length ? (
          <div className="flex flex-col gap-2">
            <p className="text-sm font-medium text-foreground">Proof of an earlier delivery</p>
            {list("proof", "Proof of an earlier delivery", "Earlier proof", proof.earlier)}
          </div>
        ) : null}
        {form.files.length ? (
          <div className="flex flex-col gap-2">
            {done || proof.earlier.length ? <p className="text-sm font-medium text-foreground">Documents</p> : null}
            {list("files", "Documents", "Document", form.files)}
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}
