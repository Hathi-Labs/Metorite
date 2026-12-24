import { useRef, useState, type KeyboardEvent, type ReactNode } from "react";

import { Badge, Button, Card, CardContent, Icon, Input, Select, SelectContent, SelectItem, SelectTrigger, SelectValue, Tabs, Textarea } from "@cc/ui/blocks";

import {
  FULL, MAX_ITEMS, MAX_NEW_PHOTOS, MAX_PHOTOS, MAX_READINGS, MAX_SHORT, answerText, answered, lacks, newKey, nextAt, putOn, readingBox, realWork, shownChecks, stillOpen, workCount, workText,
  type Boxes, type NewPhoto, type NewReading, type Photo, type Reading, type ReadingBox, type ShotBox, type ShownCheck, type SurveyForm, type Work,
} from "./data";
import { Field, InView, PickButton, StoredFile, errorProps, type Pick } from "./editor";
import { ANSWERS, UNITS, answerLabel, plural, sizeText, typedValue, whenText } from "./surveying";

export type Tab = "checklist" | "measure" | "photos" | "finish";

export interface WorkProps extends Pick {
  form: SurveyForm;
  sample: boolean;
  busy: boolean;
  /** True when no work can go out now: a write runs, the viewer is not known, or the page has sent its changes. */
  off: boolean;
  resting: boolean;
  tab: Tab;
  onTab: (tab: Tab) => void;
  boxes: Boxes;
  onBoxes: (change: (boxes: Boxes) => Boxes) => void;
  /** One change of the work. The screen refuses one that makes a save too large: it answers false, and `full` is true then. */
  onWork: (change: (work: Work) => Work, place?: string) => boolean;
  /** The place that refused a change, or "". */
  full: string;
  problems: Record<string, string>;
  onSave: () => void;
  onFinish: () => void;
}

const rowBox = "flex min-w-0 flex-col gap-2 rounded-lg border border-border px-3 py-2";
const allDone = <p className="flex items-center gap-2 text-sm text-foreground"><Icon name="CircleCheck" size={16} className="shrink-0 text-success" />Each item has its answer.</p>;
const who = (name: string, at: string): string => [name || "A member", whenText(at)].filter(Boolean).join(", ");

/** The work of a surveyor on the site: the checklist, the measurements, the photos and the finish, each one tab. */
export function WorkCard(props: WorkProps) {
  const { form, boxes, tab } = props;
  const work = realWork(boxes.work, form);
  const open = stillOpen(form, work).length;
  const tabs = [
    // Only the open items have a count, so the four tabs fit a phone.
    { id: "checklist", label: "Checks", count: open }, { id: "measure", label: "Measure" }, { id: "photos", label: "Photos" }, { id: "finish", label: "Finish" },
  ];
  return (
    <Card role="region" aria-label="Work on the site">
      <CardContent className="flex flex-col gap-4 pt-4">
        <SaveBar {...props} work={work} top />
        <div className="min-w-0 overflow-x-auto"><Tabs tabs={tabs} activeTab={tab} onTabChange={(id) => props.onTab(id as Tab)} chrome="inline" dense /></div>
        <fieldset disabled={props.busy || props.off} className="m-0 flex min-w-0 flex-col gap-4 border-0 p-0">
          {tab === "checklist" ? <ChecklistTab {...props} work={work} /> : tab === "measure" ? <MeasureTab {...props} work={work} /> : tab === "photos" ? <PhotosTab {...props} work={work} /> : <FinishTab {...props} work={work} />}
        </fieldset>
        {tab === "finish" ? null : <SaveBar {...props} work={work} />}
      </CardContent>
    </Card>
  );
}

function SaveBar(props: WorkProps & { work: Work; top?: boolean }) {
  const { work, form, sample, problems, picking } = props;
  const count = workCount(work);
  const done = shownChecks(form, work).filter((c) => !lacks(c)).length;
  const total = form.checks.length + work.items.length;
  const save = (
    <Button variant="primary" icon="Save" className={props.top ? "h-10 shrink-0" : "h-12 w-full text-base"} loading={props.busy} disabled={props.off || props.resting || picking || !count} onClick={props.onSave}>
      {props.top ? "Save" : `Save ${workText(work)}`}
    </Button>
  );
  if (!props.top) return count ? <div className="flex flex-col gap-2 border-t border-border pt-4">{save}<Full {...props} /><SaveErrors problems={problems} /></div> : null;
  return (
    <div className="flex flex-col gap-2">
      <div className="flex min-w-0 items-center justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm font-medium text-foreground">{`${done} of ${total} items answered`}</p>
          <p role="status" className={count ? "text-xs font-medium text-warning" : "text-xs text-muted-foreground"}>{count ? `${workText(work)} not saved yet` : sample ? "Try it: a sample saves nothing." : "All your work is saved."}</p>
        </div>
        {count ? save : null}
      </div>
      {count && !sample ? <p className="text-xs text-muted-foreground">It stays on this page only. A reload of the page or a closed app loses it, so save before you leave.</p> : null}
      <Full {...props} />
      <SaveErrors problems={problems} />
    </div>
  );
}

/** The words of a refused change: at the control that refused it, or in a save bar when no `at` is given. */
function Full({ full, at }: { full: string; at?: string }) {
  if (!full || (at !== undefined && at !== full)) return null;
  const text = <p role="alert" className="text-xs text-destructive">{at ? `This did not go in. ${FULL}` : FULL}</p>;
  return at ? <InView on={full}>{text}</InView> : text;
}

/** The problems of the last save that no row of the open tab shows in its place. */
function SaveErrors({ problems }: { problems: Record<string, string> }) {
  const texts = [problems.typing, problems.photos, problems.size, Object.keys(problems).some((k) => k.startsWith("fix-")) ? "A corrected measurement is not right yet. See Measure." : "",
    Object.keys(problems).some((k) => k.startsWith("note-")) ? "A note is too long. See Checks." : ""].filter(Boolean);
  return texts.length ? <p role="alert" className="text-xs text-destructive">{texts.join(" ")}</p> : null;
}

const heading = (text: string) => <h3 className="text-sm font-medium text-foreground">{text}</h3>;

// ── the checklist

type TabProps = WorkProps & { work: Work };

/** What was open at the last save comes first, and it stays in its place while the member answers, so no row moves under a thumb. */
function ChecklistTab(props: TabProps) {
  const { form, work, boxes } = props;
  const [changing, setChanging] = useState<readonly string[]>([]);
  const all = shownChecks(form, work);
  const first = all.filter((c) => !c.stored || !!lacks(c.stored));
  const rest = all.filter((c) => c.stored && !lacks(c.stored));
  const left = first.filter((c) => lacks(c)).length;
  const many = all.length >= MAX_ITEMS;
  const twice = !!boxes.typing.item.trim() && all.some((c) => c.label.trim().toLowerCase() === boxes.typing.item.trim().toLowerCase());
  const add = () => {
    const label = boxes.typing.item.trim();
    if (!label) return;
    if (many || twice || !props.onWork((w) => ({ ...w, items: [...w.items, { key: newKey(), label, answer: "", note: "", at: nextAt(w, Date.now()) }] }), "item")) return;
    props.onBoxes((b) => ({ ...b, typing: { ...b.typing, item: "" } }));
  };
  return (
    <>
      {first.length ? (
        <section className="flex flex-col gap-3">
          {heading(left ? `To do, ${left} open` : "Answered now, not saved yet")}
          <ul className="flex flex-col gap-3" aria-label="Open items">{first.map((c) => <li key={c.id}><ItemCard {...props} item={c} /></li>)}</ul>
        </section>
      ) : allDone}
      {rest.length ? (
        <section className="flex flex-col gap-2">
          {heading(`Answered (${rest.length})`)}
          <ul className="flex flex-col gap-2" aria-label="Answered items">
            {rest.map((c) => (
              <li key={c.id}>
                {c.fresh || changing.includes(c.id) ? <ItemCard {...props} item={c} /> : (
                  <AnswerRow item={c}><Button variant="ghost" size="sm" aria-label={`Change ${c.label}`} onClick={() => setChanging((l) => [...l, c.id])}>Change</Button></AnswerRow>
                )}
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      <Field id="w-item" label="Something that is not on the list" error={twice ? "The list has this item already." : undefined} hint={many ? `A checklist holds at most ${MAX_ITEMS} lines.` : "It joins the checklist of this survey."}>
        <div className="flex min-w-0 gap-2">
          <Input id="w-item" value={boxes.typing.item} maxLength={MAX_SHORT} autoComplete="off" placeholder="Broken gutter on the east side" onChange={(e) => { const { value } = e.target; props.onBoxes((b) => ({ ...b, typing: { ...b.typing, item: value } })); }}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing) add(); }} />
          <Button variant="secondary" icon="Plus" className="shrink-0" disabled={many} onClick={add}>Add</Button>
        </div>
        <Full {...props} at="item" />
      </Field>
    </>
  );
}

const TONE = { ok: "success", problem: "destructive", "not applicable": "secondary" } as const;

export function AnswerRow({ item, children, more }: { item: Partly<ShownCheck, "label" | "answer" | "note" | "stored">; children?: ReactNode; more?: ReactNode }) {
  const { stored } = item;
  return (
    <div className={rowBox}>
      <div className="flex min-w-0 items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="break-words text-sm text-foreground">{item.label}</p>
          {item.note ? <p className="whitespace-pre-line break-words text-sm text-muted-foreground">{item.note}</p> : null}
          {stored?.answer ? <p className="text-xs text-muted-foreground">{who(stored.by, stored.at)}</p> : null}
          {stored?.answer === "problem" && stored.solvedNote ? <p className="break-words text-sm text-success">{`Solved: ${stored.solvedNote} (${who(stored.solvedBy, stored.solvedAt)})`}</p> : null}
        </div>
        <span className="flex shrink-0 items-center gap-1">
          <Badge variant={item.answer ? (item.answer === "problem" && stored?.solvedNote ? "secondary" : TONE[item.answer]) : "outline"}>{answerLabel(item.answer)}</Badge>
          {children}
        </span>
      </div>
      {more}
    </div>
  );
}
type Partly<T, K extends keyof T> = { [P in K]: T[P] };

/** One item that the member answers: three wide buttons, the note, and a photo of it. */
function ItemCard(props: TabProps & { item: ShownCheck }) {
  const { item, work, form, problems } = props;
  const [noting, setNoting] = useState(false);
  const set = (change: Parameters<typeof answered>[2]) => props.onWork((w) => answered(w, item, change, Date.now()), item.id);
  const noteId = `note-${item.id}`;
  const problem = item.answer === "problem";
  const missing = lacks(item) === "needs a note";
  const shots = form.photos.filter((p) => p.item === item.id && !work.photoDrops.includes(p.id)).length + work.photos.filter((p) => p.item === item.id).length;
  // The item left the list, so its answer is an item of its own. The row can carry other words now.
  const from = work.items.find((i) => i.key === item.id)?.from;
  const now = shownChecks(form, work).find((c) => c.id === from);
  const undo = () => props.onWork((w) => (item.stored ? { ...w, answers: Object.fromEntries(Object.entries(w.answers).filter(([id]) => id !== item.id)) } : { ...w, items: w.items.filter((i) => i.key !== item.id) }));
  return (
    <div role="group" aria-label={item.label} className={missing ? "flex min-w-0 flex-col gap-2 rounded-lg border border-warning px-3 py-3" : "flex min-w-0 flex-col gap-2 rounded-lg border border-border px-3 py-3"}>
      <div className="flex min-w-0 items-start justify-between gap-2">
        <p className="min-w-0 break-words text-sm font-medium text-foreground">{item.label}</p>
        {item.fresh ? <Button variant="ghost" size="sm" className="-my-1 shrink-0" aria-label={`${item.stored ? "Undo the answer to" : "Remove"} ${item.label}`} onClick={undo}>{item.stored ? "Undo" : "Remove"}</Button> : null}
      </div>
      {from ? <p className="text-xs text-warning">{now ? `The checklist does not have these words any more. In their place it asks: ${now.label}. A save adds this item again.` : "The checklist does not have this item any more. A save adds it again."}</p> : null}
      {now?.stored && !now.answer ? <Button variant="secondary" size="sm" className="self-start whitespace-normal text-left" onClick={() => props.onWork((w) => putOn(w, item.id, now.stored!), item.id)}>{`Use this answer for: ${now.label}`}</Button> : null}
      {item.fresh && item.stored?.answer ? <p className="break-words text-xs text-muted-foreground">{`Stored now: ${answerText(item.stored)} (${who(item.stored.by, item.stored.at)}). A save replaces it.`}</p> : null}
      <div className="grid grid-cols-3 gap-2">
        {ANSWERS.map((a) => {
          const on = item.answer === a.id;
          return (
            <Button key={a.id} variant={on ? (a.id === "problem" ? "destructive" : "primary") : "secondary"} aria-pressed={on} className="h-12 w-full whitespace-normal px-1 text-xs leading-tight" onClick={() => set({ answer: a.id })}>{a.label}</Button>
          );
        })}
      </div>
      {problem || (item.answer && (item.note || noting)) ? (
        <div className="flex flex-col gap-1">
          <Textarea id={noteId} rows={2} aria-label={`Note on ${item.label}`} value={item.note} placeholder={problem ? "What is the problem? The finish needs this note." : "Note"} onChange={(e) => set({ note: e.target.value })} {...errorProps(noteId, problems[noteId])} />
          {problems[noteId] ? <p id={`${noteId}-error`} className="text-xs text-destructive">{problems[noteId]}</p> : missing ? <p className="text-xs font-medium text-warning">A problem needs a note.</p> : null}
        </div>
      ) : null}
      <div className="flex flex-wrap items-center gap-1">
        {item.answer && !problem && !item.note && !noting ? <Button variant="ghost" size="sm" icon="Pencil" onClick={() => setNoting(true)}>Add a note</Button> : null}
        {item.stored && !props.sample && typeof props.door.pickFile === "function" ? <Button variant="ghost" size="sm" icon="Camera" disabled={props.picking} onClick={() => props.onPick(item.id)}>Add a photo</Button> : null}
        {shots ? <span className="text-xs text-muted-foreground">{plural(shots, "photo", "photos")}</span> : null}
        {item.fresh ? <span className="text-xs text-muted-foreground">Not saved yet</span> : null}
      </div>
      <Full {...props} at={item.id} />
    </div>
  );
}

// ── the measurements

const OTHER = "other";

function UnitPicker(props: { id: string; value: string; disabled: boolean; onUnit: (unit: string) => void }) {
  const known = !props.value || (UNITS as readonly string[]).includes(props.value);
  const [typing, setTyping] = useState(!known);
  if (typing) {
    return (
      <div className="flex min-w-0 items-center gap-1">
        <Input id={props.id} aria-label="Unit" value={props.value} maxLength={20} autoComplete="off" placeholder="Unit" onChange={(e) => props.onUnit(e.target.value)} />
        <Button variant="ghost" size="icon-sm" icon="X" aria-label="Choose a unit from the list" onClick={() => { setTyping(false); props.onUnit(UNITS[0]); }} />
      </div>
    );
  }
  return (
    <Select value={props.value || "none"} disabled={props.disabled} onValueChange={(v) => { if (v === OTHER) { setTyping(true); props.onUnit(""); } else props.onUnit(v === "none" ? "" : v); }}>
      <SelectTrigger aria-label="Unit"><SelectValue placeholder="Unit" /></SelectTrigger>
      <SelectContent>
        {UNITS.map((u) => <SelectItem key={u} value={u}>{u}</SelectItem>)}
        <SelectItem value="none">No unit</SelectItem>
        <SelectItem value={OTHER}>Another unit...</SelectItem>
      </SelectContent>
    </Select>
  );
}

/** The measurements: a row that adds the next one fast, then each one with its correction. */
function MeasureTab(props: TabProps) {
  const { form, work, boxes, problems, busy, off } = props;
  const [error, setError] = useState<{ label?: string; value?: string }>({});
  // The unit picker keeps its own state, so it starts again when "Change" puts a unit back.
  const [turn, setTurn] = useState(0);
  const { label, value, unit } = boxes.typing;
  const type = (change: Partial<Boxes["typing"]>) => { setError({}); props.onBoxes((b) => ({ ...b, typing: { ...b.typing, ...change } })); };
  const full = form.last.readings + work.readings.length >= MAX_READINGS;
  const box = useRef<HTMLDivElement>(null);
  const focus = (id: string) => box.current?.querySelector<HTMLInputElement>(`#${id}`)?.focus();
  const add = () => {
    const number = typedValue(value);
    const bad = { label: label.trim() ? undefined : "Say what you measured.", value: number === null ? "Enter a number, such as 12.5. Use a point for the decimals." : undefined };
    setError(bad);
    if (bad.label || number === null) return focus(bad.label ? "w-label" : "w-value");
    if (!props.onWork((w) => ({ ...w, readings: [...w.readings, { key: newKey(), label: label.trim(), value: number, unit: unit.trim(), at: nextAt(w, Date.now()) }] }), "reading")) return;
    // The unit stays, and the focus goes back to the label, so the next measurement needs no tap.
    type({ label: "", value: "" });
    focus("w-label");
  };
  const onKey = (e: KeyboardEvent<HTMLInputElement>) => { if (e.key === "Enter" && !e.nativeEvent.isComposing) { if (e.currentTarget.id === "w-label" && !value.trim()) focus("w-value"); else add(); } };
  const change = (r: NewReading) => {
    props.onWork((w) => ({ ...w, readings: w.readings.filter((x) => x.key !== r.key) }));
    type({ label: r.label, value: String(r.value), unit: r.unit });
    setTurn(turn + 1);
    focus("w-value");
  };
  const none = !form.readings.length && !work.readings.length;
  return (
    <>
      <div ref={box} className="flex flex-col gap-3 rounded-lg border border-border px-3 py-3">
        <Field id="w-label" label="What you measure" error={error.label}><Input id="w-label" value={label} maxLength={MAX_SHORT} autoComplete="off" placeholder="Length of the roof" onChange={(e) => type({ label: e.target.value })} onKeyDown={onKey} {...errorProps("w-label", error.label)} /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field id="w-value" label="Value" error={error.value}><Input id="w-value" value={value} inputMode="decimal" maxLength={20} autoComplete="off" placeholder="12.5" onChange={(e) => type({ value: e.target.value })} onKeyDown={onKey} {...errorProps("w-value", error.value)} /></Field>
          <Field id="w-unit" label="Unit"><UnitPicker key={turn} id="w-unit" value={unit} disabled={busy || off} onUnit={(u) => type({ unit: u })} /></Field>
        </div>
        <Button variant="secondary" icon="Plus" className="h-11 w-full" disabled={full} onClick={add}>Add the measurement</Button>
        <Full {...props} at="reading" />
        {full ? <p className="text-xs text-muted-foreground">{`A survey holds at most ${MAX_READINGS} measurements, with the ones that were taken out.`}</p> : null}
      </div>
      {none ? <p className="text-sm text-muted-foreground">No measurement yet. The unit stays for the next one.</p> : (
        <ul className="flex flex-col gap-2" aria-label="Measurements">
          {[...work.readings].reverse().map((r) => (
            <li key={r.key} className="flex min-w-0 items-center justify-between gap-2 rounded-lg border border-border px-3 py-2">
              <span className="min-w-0"><span className="block break-words text-sm text-foreground">{r.label}</span><span className="text-xs text-muted-foreground">Not saved yet</span></span>
              <span className="flex shrink-0 items-center gap-1">
                <span className="text-sm font-medium tabular-nums text-foreground">{sizeText(r)}</span>
                <Button variant="ghost" size="sm" aria-label={`Change ${r.label}`} disabled={!!(label.trim() || value.trim())} onClick={() => change(r)}>Change</Button>
                <Button variant="ghost" size="icon-sm" icon="X" aria-label={`Remove ${r.label}`} onClick={() => props.onWork((w) => ({ ...w, readings: w.readings.filter((x) => x.key !== r.key) }))} />
              </span>
            </li>
          ))}
          {[...form.readings].reverse().map((r) => <li key={r.id}><SavedReading {...props} reading={r} error={problems[`fix-${r.id}`]} /></li>)}
        </ul>
      )}
    </>
  );
}

export function ReadingRow({ reading: r, children }: { reading: Reading; children?: ReactNode }) {
  return (
    <div className={rowBox}>
      <div className="flex min-w-0 items-start justify-between gap-2">
        <span className="min-w-0">
          <span className="block break-words text-sm text-foreground">{r.label}</span>
          <span className="block text-xs text-muted-foreground">{who(r.by, r.at)}</span>
          {r.fixedAt || r.fixedBy ? <span className="block break-words text-xs text-warning">{`Corrected by ${who(r.fixedBy, r.fixedAt)}${r.was ? `. It was ${r.was}` : ""}.`}</span> : null}
        </span>
        <span className="shrink-0 text-sm font-medium tabular-nums text-foreground">{sizeText(r)}</span>
      </div>
      {children}
    </div>
  );
}

function SavedReading(props: TabProps & { reading: Reading; error?: string }) {
  const { reading: r, error, onWork } = props;
  // The boxes of the page, and not the ones that differ: a box that is equal again must stay open.
  const box = props.boxes.work.fixes[r.id] as ReadingBox | undefined;
  const out = props.boxes.work.drops.includes(r.id);
  const id = `fix-${r.id}`;
  const set = (change: Partial<ReadingBox>) => onWork((w) => ({ ...w, fixes: { ...w.fixes, [r.id]: { ...(w.fixes[r.id] ?? readingBox(r)), ...change } } }), id);
  const undo = () => onWork((w) => ({ ...w, fixes: Object.fromEntries(Object.entries(w.fixes).filter(([k]) => k !== r.id)), drops: w.drops.filter((d) => d !== r.id) }));
  return (
    <ReadingRow reading={r}>
      {out ? (
        <div className="flex items-center justify-between gap-2"><span className="text-xs font-medium text-warning">It is taken out when you save.</span><Button variant="ghost" size="sm" onClick={undo}>Undo</Button></div>
      ) : box ? (
        <div className="flex flex-col gap-2">
          <Input id={id} aria-label="What was measured" value={box.label} maxLength={MAX_SHORT} autoComplete="off" onChange={(e) => set({ label: e.target.value })} {...errorProps(id, error)} />
          <div className="grid grid-cols-2 gap-2">
            <Input aria-label={`New value of ${r.label}`} value={box.value} inputMode="decimal" maxLength={20} autoComplete="off" onChange={(e) => set({ value: e.target.value })} />
            <UnitPicker id={`${id}-unit`} value={box.unit} disabled={props.busy || props.off} onUnit={(unit) => set({ unit })} />
          </div>
          {error ? <p id={`${id}-error`} className="text-xs text-destructive">{error}</p> : <p className="text-xs text-muted-foreground">Not saved yet. The page keeps the old value beside the new one.</p>}
          <div className="flex flex-wrap gap-1">
            <Button variant="ghost" size="sm" onClick={undo}>Undo</Button>
            <Button variant="ghost" size="sm" onClick={() => onWork((w) => ({ ...w, fixes: Object.fromEntries(Object.entries(w.fixes).filter(([k]) => k !== r.id)), drops: [...w.drops, r.id] }))}>Take it out</Button>
          </div>
        </div>
      ) : <Button variant="ghost" size="sm" className="self-start" aria-label={`Correct ${r.label}`} onClick={() => set({})}>Correct</Button>}
      <Full {...props} at={id} />
    </ReadingRow>
  );
}

// ── the photos

const NO_ITEM = "none";

function PhotoBoxes(props: TabProps & { id: string; label: string; item: string; onSet: (change: Partial<ShotBox>) => void }) {
  return (
    <div className="grid min-w-0 gap-2 @[32rem]:grid-cols-2">
      <Input id={props.id} aria-label="What the photo shows" value={props.label} maxLength={MAX_SHORT} autoComplete="off" placeholder="What it shows" onChange={(e) => props.onSet({ label: e.target.value })} />
      <Select value={props.item || NO_ITEM} disabled={props.busy || props.off} onValueChange={(v) => props.onSet({ item: v === NO_ITEM ? "" : v, of: props.form.checks.find((c) => c.id === v)?.label ?? "", from: undefined })}>
        <SelectTrigger aria-label="Item of the checklist"><SelectValue placeholder="No item" /></SelectTrigger>
        <SelectContent>
          <SelectItem value={NO_ITEM}>No item of the checklist</SelectItem>
          {props.form.checks.map((c) => <SelectItem key={c.id} value={c.id}>{c.label}</SelectItem>)}
        </SelectContent>
      </Select>
    </div>
  );
}

function PhotosTab(props: TabProps) {
  const { form, work, sample, onWork, door } = props;
  const setNew = (p: NewPhoto, change: Partial<ShotBox>) => onWork((w) => ({ ...w, photos: w.photos.map((x) => (x.key === p.key ? { ...x, ...change } : x)) }), p.key);
  const shotBox = (p: Photo): ShotBox => ({ label: p.label, item: p.item, of: form.checks.find((c) => c.id === p.item)?.label ?? "" });
  const undo = (p: Photo) => onWork((w) => ({ ...w, photoFixes: Object.fromEntries(Object.entries(w.photoFixes).filter(([k]) => k !== p.id)), photoDrops: w.photoDrops.filter((d) => d !== p.id) }));
  const many = form.last.photos + work.photos.length >= MAX_PHOTOS;
  const full = many || work.photos.length >= MAX_NEW_PHOTOS;
  if (sample) return <p className="text-sm text-muted-foreground">A sample takes no photo. On your own survey you add photos here, each with its words and its item.</p>;
  return (
    <>
      <PickButton {...props} label="Add a photo" full={full} big />
      <Full {...props} at="photo" />
      {full ? <p className="text-xs text-muted-foreground">{many ? `A survey holds at most ${MAX_PHOTOS} photos, with the ones that were taken out.` : `One save takes ${MAX_NEW_PHOTOS} new photos. Save now, then add more.`}</p> : null}
      {!form.photos.length && !work.photos.length ? <p className="text-sm text-muted-foreground">No photo yet. An item of the checklist has its own photo button too.</p> : (
        <ul className="flex flex-col gap-2" aria-label="Photos">
          {[...work.photos].reverse().map((p) => (
            <li key={p.key} className={rowBox}>
              <div className="flex min-w-0 items-center gap-3">
                <Icon name="Camera" size={16} className="shrink-0 text-muted-foreground" />
                <span className="flex min-w-0 flex-1 flex-col"><span className="truncate text-sm text-foreground">{p.name || "Photo"}</span><span className="text-xs text-muted-foreground">{p.id ? "Uploaded, not saved yet" : "This preview does not save it"}</span></span>
                <Button variant="ghost" size="sm" aria-label={`Remove ${p.name || "the photo"}`} onClick={() => onWork((w) => ({ ...w, photos: w.photos.filter((x) => x.key !== p.key) }))}>Remove</Button>
              </div>
              <PhotoBoxes {...props} id={`photo-${p.key}`} label={p.label} item={p.item} onSet={(c) => setNew(p, c)} />
              <Full {...props} at={p.key} />
            </li>
          ))}
          {[...form.photos].reverse().map((p, i) => {
            const box = props.boxes.work.photoFixes[p.id];
            const out = props.boxes.work.photoDrops.includes(p.id);
            const name = p.label || `Photo ${form.photos.length - i}`;
            return (
              <li key={p.id} className={rowBox}>
                <StoredFile door={door} object="survey_photo" record={p.id} field="photo" file={p.file} label={name} detail={[form.checks.find((c) => c.id === p.item)?.label, who(p.by, p.at)].filter(Boolean).join(" · ")}>
                  {out ? <div className="flex items-center justify-between gap-2"><span className="text-xs font-medium text-warning">It is taken out when you save. The file goes for good.</span><Button variant="ghost" size="sm" onClick={() => undo(p)}>Undo</Button></div>
                    : box ? (
                      <>
                        <PhotoBoxes {...props} id={`photo-${p.id}`} label={box.label} item={box.item} onSet={(c) => onWork((w) => ({ ...w, photoFixes: { ...w.photoFixes, [p.id]: { ...(w.photoFixes[p.id] ?? shotBox(p)), ...c } } }), p.id)} />
                        <div className="flex flex-wrap gap-1"><Button variant="ghost" size="sm" onClick={() => undo(p)}>Undo</Button>
                          <Button variant="ghost" size="sm" onClick={() => onWork((w) => ({ ...w, photoFixes: Object.fromEntries(Object.entries(w.photoFixes).filter(([k]) => k !== p.id)), photoDrops: [...w.photoDrops, p.id] }))}>Take it out</Button></div>
                      </>
                    ) : <Button variant="ghost" size="sm" className="self-start" aria-label={`Change ${name}`} onClick={() => onWork((w) => ({ ...w, photoFixes: { ...w.photoFixes, [p.id]: shotBox(p) } }), p.id)}>Change</Button>}
                  <Full {...props} at={p.id} />
                </StoredFile>
              </li>
            );
          })}
        </ul>
      )}
    </>
  );
}

// ── the finish

function FinishTab(props: TabProps) {
  const { form, work, problems } = props;
  const open = stillOpen(form, work);
  const count = workCount(work);
  const found = shownChecks(form, work).filter((c) => c.answer === "problem" && !(c.stored?.solvedNote)).length;
  return (
    <>
      {open.length ? (
        <section className="flex flex-col gap-2">
          {heading(`${plural(open.length, "item is", "items are")} still open`)}
          <ul className="flex flex-col divide-y divide-border rounded-lg border border-border" aria-label="Items that are still open">
            {open.map((o) => (
              <li key={o.id} className="flex min-w-0 items-center justify-between gap-2 px-3 py-2 text-sm">
                <span className="min-w-0 break-words text-foreground">{o.label}</span><span className="shrink-0 text-xs font-medium text-warning">{o.why}</span>
              </li>
            ))}
          </ul>
          <Button variant="secondary" size="sm" className="self-start" onClick={() => props.onTab("checklist")}>Go to the checklist</Button>
        </section>
      ) : allDone}
      <p className="text-sm text-muted-foreground">
        {[found ? `${plural(found, "problem", "problems")} found.` : "No problem found.", `${plural(form.readings.length + work.readings.length, "measurement", "measurements")} and ${plural(form.photos.length + work.photos.length, "photo", "photos")}`, "in the survey."].join(" ")}
      </p>
      <SaveErrors problems={problems} />
      {problems.open ? <p role="alert" className="text-sm text-destructive">{problems.open} Answer each item, and write a note for each problem.</p> : null}
      <Button variant="primary" icon="ClipboardCheck" className="h-12 w-full text-base" loading={props.busy} disabled={props.off || props.resting || props.picking} onClick={props.onFinish}>Finish the survey</Button>
      <p className="text-xs text-muted-foreground">{[count ? `This saves ${workText(work)} too.` : "", "The survey then waits for a review."].filter(Boolean).join(" ")}</p>
    </>
  );
}
