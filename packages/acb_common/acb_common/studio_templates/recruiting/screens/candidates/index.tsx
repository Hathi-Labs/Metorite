import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  Alert, AlertDescription, AlertTitle, AppShell, Badge, Button, DataTable, EmptyState, FilterBar, KanbanBoard, Skeleton, StatTile, useMe,
} from "@cc/ui/blocks";
import type { PickedFile, Row, StudioDataDoor } from "@cc/ui/blocks";

import {
  MAX_FILES, NO_VIEWER, afterPlan, candidateFormOf, candidatePlan, candidateProblems, candidateRowOf, changedSince, createdId, isMine,
  joiningText, movePlan, newCandidate, newKey, newOpening, notKept, notePlan, notesOf, offerPlan, openingChoices, openingFormOf, openingName,
  openingPlan, openingProblems, openingRowOf, openingRowOfForm, openingStatusPlan, ownerChoices, ownerPlan, rejectPlan, rowOf, viewerEmail,
  type Author, type CandidateForm, type CandidateRow, type NoteDraft, type OfferDraft, type OpeningForm, type OpeningRow, type Part, type Person,
  type Plan,
} from "./data";
import { FIRST_SAVE_TEXT, READ_FAILED, STORED_NOW, sendOnce, type LostWrites } from "./lost";
import { CandidateEditor, OpeningEditor, plural } from "./editor";
import {
  OPENING_STATUSES, STAGES, dayText, daysInStage, daysText, isActive, isDay, isStuck, isoDay, longestFirst, moveKind, openingStatusOf,
  seatsOf, seatsText, stageOf, stageText, summaryOf, timeOf, type OpeningStatus, type Stage,
} from "./hiring";
import { copyOfOpening, isSampleId, sampleCandidates, sampleOpenings } from "./samples";
import { CandidateView, OpeningView, type Panel } from "./view";

/** The most pages that one read takes: 20 pages of 100 rows. */
const MAX_PAGES = 20;
/** The most rows that one read shows. */
export const MAX_ROWS = MAX_PAGES * 100;
/** The most cards of one stage on the board and in the list. The page says when a stage holds more. */
const STAGE_CARDS = 50;

/**
 * The rows of a list action, page by page: the door serves at most 100 rows a call. After a full
 * read, one more read of one row tells if the store holds more rows than the page shows.
 */
async function readPages(door: StudioDataDoor, action: string, args: Record<string, unknown> = {}): Promise<{ rows: Row[]; more: boolean }> {
  const out: Row[] = [];
  for (let page = 0; page < MAX_PAGES; page += 1) {
    const rows = await door.read({ action, args: { ...args, limit: 100, offset: page * 100 } });
    out.push(...rows);
    if (rows.length < 100) return { rows: out, more: false };
  }
  return { rows: out, more: (await door.read({ action, args: { ...args, limit: 1, offset: MAX_ROWS } })).length > 0 };
}

/** One saved candidate with the notes. Only this read asks for the notes, so a list never holds a score or a reason. */
async function readCandidate(door: StudioDataDoor, record: Row): Promise<CandidateForm> {
  const filter = [{ field: "candidate", op: "eq", value: String(record.id) }];
  const { rows } = await readPages(door, "object:candidate_note.list", { filter });
  return candidateFormOf(record, notesOf(rows));
}

/** One record by its id, also one that the 2,000 rows of the list leave out. Null when the store does not hold it. */
async function readRecord(door: StudioDataDoor, object: "candidate" | "opening", id: string): Promise<Row | null> {
  try {
    const rows = await door.read({ action: ["object:", object, ".get"].join(""), args: { id } });
    return rows.find((r) => String(r.id) === id) ?? null;
  } catch (e) {
    // The door says that a record is gone in words only. Any other failure is a failed read.
    if (e instanceof Error && /record is gone/i.test(e.message)) return null;
    throw e;
  }
}

/** All records of the last read. */
interface Records {
  candidates: Row[];
  openings: Row[];
}

/** What is open: one candidate or one opening, in the editor or on its page. `before` is the record as the page read it. */
type OpenOf<K extends string, F> = { kind: K; mode: "edit" | "view"; form: F; before?: F };
type Open = OpenOf<"candidate", CandidateForm> | OpenOf<"opening", OpeningForm>;
/** The same without the editor: what a write reads again and shows. */
type Shown = { kind: "candidate"; form: CandidateForm } | { kind: "opening"; form: OpeningForm };

/** The page of a record as the store holds it. */
const viewOf = (s: Shown): Open => (s.kind === "candidate"
  ? { kind: "candidate", mode: "view", form: s.form, before: s.form }
  : { kind: "opening", mode: "view", form: s.form, before: s.form });

/** The name of a record in a notice. */
const nameOf = (s: Shown): string => (s.kind === "candidate" ? s.form.name : s.form.title).trim() || ["The", s.kind].join(" ");

/** The result of the last action, shown at the top of the page. A screen sits in a frame as tall as its content, so a
 * toast or a dialog of the frame can draw out of sight: each result and each question stays in the page. */
type Notice = { tone: "success" | "error"; title: string; text?: string };

/**
 * The changes that one page of a live app can send. Each change waits for the member to approve its own card, and
 * the frame of a screen takes at most 5 of them for each page load. The app counts them, so it can warn before the
 * last one and never offer a change that cannot go.
 */
export const CHANGES_PER_PAGE = 5;

/** The words of a write that did not land, with the next step. */
function notSaved(message: string | undefined, what: string): Notice {
  if (/declined/i.test(message ?? "")) {
    return { tone: "error", title: [what, "is not saved"].join(" "), text: "You declined the change. Do it again when you are ready." };
  }
  if (/changed after the card/i.test(message ?? "")) {
    return { tone: "error", title: [what, "is not saved"].join(" "), text: "The record changed before you approved the card, so nothing is written. Open it again, check it, then try again." };
  }
  return { tone: "error", title: [what, "is not saved"].join(" "), text: [message ?? "The change did not go through.", "Try again."].join(" ") };
}

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
const NO_DRAFTS: Record<Part, boolean> = { note: false, offer: false, reject: false, owner: false };
const partsOf = (d: Record<Part, boolean>): Part[] => (Object.keys(d) as Part[]).filter((p) => d[p]);
const ANY = "all";
type PageId = "pipeline" | "mine" | "openings";

export default function Screen({ door }: { door: StudioDataDoor }) {
  const me = useMe();
  const myEmail = viewerEmail(me);
  const [now, setNow] = useState(() => Date.now());
  const today = isoDay(now);

  const [records, setRecords] = useState<Records | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  // True after the first read that worked. Before it, the page does not know which openings exist.
  const [loaded, setLoaded] = useState(false);
  // The names of what the store holds more of than one read takes.
  const [capped, setCapped] = useState<string[]>([]);
  const [page, setPage] = useState<PageId>("pipeline");
  const [open, setOpen] = useState<Open | null>(null);
  const [panel, setPanel] = useState<Panel>(null);
  // Changes after a new note and after a stale read, so the note box starts empty.
  const [boxVersion, setBoxVersion] = useState(0);
  const [tried, setTried] = useState(false);
  const [busy, setBusy] = useState(false);
  const [samplesHidden, setSamplesHidden] = useState(false);
  const [sampleEdits, setSampleEdits] = useState<{ candidates?: CandidateForm[]; openings?: OpeningForm[] }>({});
  const [leaving, setLeaving] = useState<null | (() => void)>(null);
  // Which parts of the candidate page hold typed text that is not saved yet.
  const [drafts, setDrafts] = useState(NO_DRAFTS);
  const [notice, setNotice] = useState<Notice | null>(null);
  // True only while one write waits for its card. `busy` is also true while the page reads before and after it.
  const [waiting, setWaiting] = useState(false);
  const [slow, setSlow] = useState(false);
  const [changes, setChanges] = useState(0);
  // A file that the page picks or uploads now. The save waits for it, so a record never goes without its file.
  const [picking, setPicking] = useState(false);
  const [pickError, setPickError] = useState<string | null>(null);
  // The number of the last pick. A pick that the member skipped or left has an older number, and its file is dropped.
  const pickRun = useRef(0);
  // The number of the last open. A record that loads after the member went on has an older number, and it does not open.
  const openRun = useRef(0);
  // The test door of the Studio IDE writes to memory at once, with no card and no limit.
  const left = door.sample ? Number.POSITIVE_INFINITY : CHANGES_PER_PAGE - changes;
  // The writes whose answer was lost. The next save of the same form looks for its own before it sends anything (`lost.ts`).
  const lostSave = useRef<LostWrites>(new Map());
  const run = async (plan: Plan, at: number) => {
    const candidate = plan.action.startsWith("object:candidate.");
    setWaiting(true);
    try {
      return await sendOnce(door, lostSave.current, String(plan.args.id ?? `new-${at}`), plan,
        candidate ? ["name", "email", "opening", "added_by_email"] : ["title", "team", "location"],
        ((candidate ? records?.candidates : records?.openings) ?? []).map((r) => String(r.id)), () => { if (!door.sample) setChanges((n) => n + 1); });
    } finally {
      setWaiting(false);
    }
  };
  const [q, setQ] = useState("");
  const [openingFilter, setOpeningFilter] = useState(ANY);
  const [stuckOnly, setStuckOnly] = useState(false);
  const [withRejected, setWithRejected] = useState(false);
  const [sort, setSort] = useState("longest");
  const [openingStatus, setOpeningStatus] = useState(ANY);
  const [openingSort, setOpeningSort] = useState("target");

  // The clock of the days in a stage: it moves each minute, so a page that stays open stays right.
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 60_000);
    return () => clearInterval(t);
  }, []);

  const load = useCallback(async (): Promise<Records | null> => {
    try {
      const [candidates, openings] = await Promise.all([readPages(door, "object:candidate.list"), readPages(door, "object:opening.list")]);
      const fresh = { candidates: candidates.rows, openings: openings.rows };
      setCapped([candidates.more ? "candidates" : "", openings.more ? "openings" : ""].filter(Boolean));
      setRecords(fresh);
      setLoaded(true);
      setFailed(null);
      return fresh;
    } catch (e) {
      setFailed(e instanceof Error && e.message ? e.message : "The candidates did not load.");
      setRecords((r) => r ?? { candidates: [], openings: [] });
      return null;
    }
  }, [door]);
  useEffect(() => {
    void load();
  }, [load]);

  // A success notice closes after 6 s. An error stays until the next action.
  useEffect(() => {
    if (notice?.tone !== "success") return;
    const t = setTimeout(() => setNotice(null), 6000);
    return () => clearTimeout(t);
  }, [notice]);
  // A write on the live app waits for the member to approve its card, under the app. After a moment the page says so.
  useEffect(() => {
    if (!waiting || door.sample) {
      setSlow(false);
      return;
    }
    const t = setTimeout(() => setSlow(true), 1200);
    return () => clearTimeout(t);
  }, [waiting, door]);

  const real = useMemo(() => (records?.candidates ?? []).map(candidateRowOf), [records]);
  const realOpenings = useMemo(() => (records?.openings ?? []).map(openingRowOf), [records]);
  // The samples show only while the app holds no candidate and no opening.
  const showSamples = records !== null && !failed && !real.length && !realOpenings.length && !samplesHidden;
  const sampleForms = useMemo(() => ({
    candidates: sampleEdits.candidates ?? sampleCandidates(now, me), openings: sampleEdits.openings ?? sampleOpenings(now),
  }), [sampleEdits, now, me]);
  const rows = useMemo(() => (showSamples ? sampleForms.candidates.map((f) => rowOf(f, true)) : real), [showSamples, sampleForms, real]);
  const openings = useMemo(() => (showSamples ? sampleForms.openings.map((f) => openingRowOfForm(f, true)) : realOpenings), [showSamples, sampleForms, realOpenings]);
  // The owner box offers real members only: the viewer and the owners of real candidates, never a made-up sample person.
  const choices = useMemo(() => ownerChoices(real, me), [real, me]);
  const openingById = useMemo(() => new Map(openings.map((o) => [o.id, o])), [openings]);
  const jobOf = useCallback((r: { opening: string }) => openingById.get(r.opening)?.title || (r.opening ? "Opening not found" : "No opening"), [openingById]);

  // "Mine" fails closed: with no email, the page cannot tell which candidate is the viewer's, so it shows none.
  const mine = useMemo(() => rows.filter((r) => isActive(r.stage) && isMine(r, me)), [rows, me]);
  const active = useMemo(() => rows.filter((r) => isActive(r.stage)), [rows]);
  const summary = summaryOf(rows, openings, now);

  const matches = useCallback((words: readonly string[]) => {
    const text = q.trim().toLowerCase();
    return !text || words.join(" ").toLowerCase().includes(text);
  }, [q]);
  const base = page === "mine" ? mine : rows;
  const shown = useMemo(() => {
    const list = base.filter((r) => (openingFilter === ANY || r.opening === openingFilter) && (!stuckOnly || isStuck(r, now))
      && matches([r.name, r.email, r.phone, r.ownerName, r.owner, jobOf(r)]));
    return [...list].sort((a, b) => (sort === "name" ? a.name.localeCompare(b.name)
      : sort === "newest" ? (timeOf(b.addedAt) ?? 0) - (timeOf(a.addedAt) ?? 0) || a.name.localeCompare(b.name) : longestFirst(a, b)));
  }, [base, openingFilter, stuckOnly, now, matches, jobOf, sort]);
  const shownOpenings = useMemo(() => {
    const list = openings.filter((o) => (openingStatus === ANY || o.status === openingStatus) && matches([o.title, o.team, o.location]));
    return [...list].sort((a, b) => (openingSort === "title" ? 0 : (a.targetDate || "9999").localeCompare(b.targetDate || "9999")) || a.title.localeCompare(b.title));
  }, [openings, openingStatus, matches, openingSort]);
  const clearFilters = () => { setQ(""); setOpeningFilter(ANY); setStuckOnly(false); setOpeningStatus(ANY); };

  // ── open and leave ─────────────────────────────────────────────────────────
  const sample = !!open && isSampleId(open.form.id);
  const dirty = !!open && open.mode === "edit" && !same(open.form, open.before);
  const drafting = partsOf(drafts).length > 0;
  const onDraft = useCallback((part: Part, typed: boolean) => setDrafts((d) => (d[part] === typed ? d : { ...d, [part]: typed })), []);

  /** Stop the wait for a file. Its file reaches no record, also when the upload ends later. */
  const dropPick = () => {
    pickRun.current += 1;
    setPicking(false);
    setPickError(null);
  };

  /** Start on another record or page. Each load and each pick of before is out of date now. */
  const turn = () => {
    openRun.current += 1;
    dropPick();
    setTried(false);
    setPanel(null);
    setNotice(null);
    return openRun.current;
  };

  /** Leave what is open. A change that is not saved, typed text, or a file that still uploads asks first. */
  const leave = (then: () => void) => {
    const go = () => { turn(); then(); };
    if (dirty || picking || (drafting && open?.mode === "view")) setLeaving(() => go);
    else go();
  };

  const openCandidate = async (row: CandidateRow, then: Panel = null) => {
    const at = turn();
    if (isSampleId(row.id)) {
      const form = sampleForms.candidates.find((f) => f.id === row.id);
      if (form) { setOpen(viewOf({ kind: "candidate", form })); setPanel(then); }
      return;
    }
    const record = records?.candidates.find((r) => String(r.id) === row.id);
    if (!record) return;
    try {
      const form = await readCandidate(door, record);
      if (at !== openRun.current) return;
      if (!failed) lostSave.current.delete(row.id);
      setOpen(viewOf({ kind: "candidate", form }));
      setPanel(then);
    } catch {
      if (at !== openRun.current) return;
      setNotice({ tone: "error", title: "The candidate did not open", text: "The interview notes did not load. Check the connection, then try again." });
    }
  };

  const openOpening = (id: string) => {
    turn();
    if (!failed) lostSave.current.delete(id);
    const record = realOpenings.length ? records?.openings.find((r) => String(r.id) === id) : undefined;
    const form = record ? openingFormOf(record) : sampleForms.openings.find((f) => f.id === id);
    if (form) setOpen(viewOf({ kind: "opening", form }));
  };

  /** Open the editor of a new record. A record names the member who writes it, so with no email the app writes nothing. */
  const startOpening = (form: OpeningForm, words?: Notice) => {
    turn();
    if (!myEmail) {
      setNotice({ tone: "error", title: "You cannot add an opening here", text: NO_VIEWER });
      return;
    }
    setOpen({ kind: "opening", mode: "edit", form, before: form });
    if (words) setNotice(words);
  };
  const startCandidate = (opening = "") => {
    if (!loaded) return;
    turn();
    if (!myEmail) {
      setNotice({ tone: "error", title: "You cannot add a candidate here", text: NO_VIEWER });
      return;
    }
    // Each candidate belongs to an opening, so the first step of a new app is an opening.
    if (!openingChoices(realOpenings, "").length) {
      startOpening(newOpening(), { tone: "success", title: "Add an opening first", text: "Each candidate belongs to an opening. Save the opening, then add the candidate." });
      return;
    }
    const form = newCandidate(me, opening);
    setOpen({ kind: "candidate", mode: "edit", form, before: form });
  };

  /** Ask the page for one file. It goes to the record that was open at the click, and to no other record. */
  const pickFile = () => {
    if (!door.pickFile || picking || busy || !open || open.mode !== "edit" || open.form.files.length >= MAX_FILES) return;
    pickRun.current += 1;
    const at = pickRun.current;
    setPicking(true);
    setPickError(null);
    // No wait before the door call: the click of the member must reach the page at once, so the picker opens.
    let asked: Promise<PickedFile | null>;
    try {
      asked = door.pickFile({ object: open.kind, field: open.kind === "candidate" ? "resume" : "files", accept: "image/*,.pdf" });
    } catch (e) {
      asked = Promise.reject(e);
    }
    asked.then(
      (file) => {
        if (at !== pickRun.current) return;
        setPicking(false);
        if (!file) return;
        const item = { key: newKey(), id: file.id, name: file.name, mime: file.mime, size: file.size };
        setOpen((o) => (!o || o.mode !== "edit" ? o
          : o.kind === "candidate" ? { ...o, form: { ...o.form, files: [...o.form.files, item] } } : { ...o, form: { ...o.form, files: [...o.form.files, item] } }));
      },
      (e: unknown) => {
        if (at !== pickRun.current) return;
        setPicking(false);
        setPickError(e instanceof Error && e.message ? e.message : "The file did not upload. Try again.");
      },
    );
  };

  // ── the writes ─────────────────────────────────────────────────────────────
  /** Read one record again by its id, with the notes of a candidate. Null when it is gone. */
  const readShown = async (kind: Open["kind"], id: string): Promise<Shown | null> => {
    const record = await readRecord(door, kind, id);
    if (kind === "opening") return record ? { kind, form: openingFormOf(record) } : null;
    return record ? { kind, form: await readCandidate(door, record) } : null;
  };

  /**
   * Show a record after the write `at`, or the list when it is gone. The member can open another record while the card
   * waits, and the end of the write must not replace it. A leave question of before is out of date. A move on the
   * board starts with nothing open (`opened` false), so its end opens nothing. `keepPanel` leaves the open offer or
   * reject form with its text, for a new note that lands beside it.
   */
  const showAfter = (next: Shown | null, kind: Open["kind"], id: string | null, at: number, opened: boolean, keepPanel = false) => {
    const own = openRun.current === at;
    if (own) setLeaving(null);
    if (own && !(keepPanel && next)) setPanel(null);
    setOpen((o) => {
      if (opened && own) return next ? viewOf(next) : null;
      // The member went away and opened the same record again. With no fresh read, that page stays, with its text.
      return next && !!id && o?.mode === "view" && o.kind === kind && o.form.id === id ? viewOf(next) : o;
    });
  };

  /**
   * Read the record again just before a write, and compare it with the read of the page. When another member changed
   * any field, a note or a file, write nothing: show the record as it is now, and say so. Answers true when the write
   * may go. A new record needs no check.
   *
   * Each update also names the file field, so the platform keeps the time of the record that its card read, and
   * refuses the write when the record changed before Approve (`record_changed`).
   */
  const checkFresh = async (before: Shown | null, edited: string, at: number, opened: boolean): Promise<boolean> => {
    if (!before?.form.id) return true;
    const what = before.kind;
    let current: Shown | null = null;
    try {
      current = await readShown(what, before.form.id);
    } catch {
      setNotice(lostSave.current.has(before.form.id)
        ? { tone: "error", title: ["The change to", nameOf(before), "may be saved"].join(" "), text: READ_FAILED }
        : { tone: "error", title: [nameOf(before), "could not be checked"].join(" "), text: "Nothing is saved. Check the connection, then try again." });
      return false;
    }
    if (changedSince<CandidateForm | OpeningForm>(before.form, current?.form ?? null)) {
      // The page goes on with the new record: the note box and the step form start again. The owner box stays with the page.
      const own = opened && openRun.current === at;
      const lost = !own ? "" : edited || notKept(partsOf(drafts).filter((p) => p !== "owner" || !current));
      if (own) setBoxVersion((n) => n + 1);
      showAfter(current, what, before.form.id, at, opened);
      if (current && lostSave.current.has(before.form.id)) {
        lostSave.current.delete(before.form.id);
        setNotice({ tone: "error", title: ["Check", nameOf(before)].join(" "), text: STORED_NOW });
        void load();
        return false;
      }
      // The member can have another record open by now, so the title names this one.
      setNotice({ tone: "error", title: [nameOf(before), current ? "changed. Check it, then try again." : "is not in the app any more"].join(" "),
        text: [current ? ["Another member changed this", what, "after you opened it."].join(" ") : ["The store does not hold this", what, "now."].join(" "),
          "Nothing is saved.", lost].filter(Boolean).join(" ") });
      void load();
      return false;
    }
    return true;
  };

  /**
   * The one way of each write: check the record, send ONE write, read again, and say what happened. `before` is the
   * record as the page read it, or null for a new one. `edited` says what a stale read
   * drops from the editor. `part` is the typed text that the write saves. Each other typed text stays on the page.
   */
  const write = async (w: { kind: Open["kind"]; before: Shown | null; plan: Plan; edited?: string; what: string; done: Notice; opened: boolean; part?: Part }) => {
    const at = openRun.current;
    setLeaving(null);
    setBusy(true);
    setNotice(null);
    try {
      if (!(await checkFresh(w.before, w.edited ?? "", at, w.opened))) return;
      const res = await run(w.plan, at);
      if (res.unsure) {
        if (await checkFresh(w.before, "", at, w.opened)) setNotice({ tone: "error", title: [w.what, "may not be saved"].join(" "), text: res.message });
        void load();
        return;
      }
      if (!res.ok) {
        setNotice(notSaved(res.message, w.what));
        return;
      }
      // The write landed. When the read after it fails, the page closes the record and says so, because what it
      // shows is out of date, and a second save of a new record would make it twice.
      const id = w.before?.form.id ?? createdId(res.data);
      const [next] = await Promise.all([id ? readShown(w.kind, id).catch(() => null) : null, load()]);
      const own = w.opened && openRun.current === at;
      if (w.part === "note" && own) setBoxVersion((n) => n + 1);
      showAfter(next, w.kind, id, at, w.opened, w.part === "note");
      setTried(false);
      setNotice(res.edited ? { tone: "error", title: ["Check", w.what].join(" "), text: FIRST_SAVE_TEXT } : next ? w.done : { ...w.done, text: [w.done.text, "It is saved, but the page could not read it again. Open it from the list to check it.",
        own ? notKept(partsOf(drafts).filter((p) => p !== w.part)) : ""].filter(Boolean).join(" ") });
    } catch {
      if (openRun.current === at) setLeaving(null);
      setNotice({ tone: "error", title: [w.what, "may not be saved"].join(" "), text: "The connection dropped. Open the list to check, then try again." });
    } finally {
      setBusy(false);
    }
  };

  const save = () => {
    if (!open || open.mode !== "edit" || busy || picking || left <= 0) return;
    setTried(true);
    const found = open.kind === "candidate" ? candidateProblems(open.form) : openingProblems(open.form);
    const count = Object.keys(found).length;
    if (!myEmail || count) {
      setNotice({ tone: "error", title: ["The", open.kind, "is not saved yet"].join(" "),
        text: !myEmail ? NO_VIEWER : ["Fix", count === 1 ? "the field" : "the fields", "marked in red, then try again."].join(" ") });
      return;
    }
    const name = open.kind === "candidate" ? open.form.name.trim() : open.form.title.trim();
    const before: Shown | null = !open.form.id || !open.before ? null
      : open.kind === "candidate" ? { kind: "candidate", form: open.before as CandidateForm } : { kind: "opening", form: open.before as OpeningForm };
    void write({
      kind: open.kind, before, opened: true, what: name,
      plan: open.kind === "candidate" ? candidatePlan(open.form, Date.now()) : openingPlan(open.form),
      edited: "Your typed edits and the files that you added are not kept. Edit it again if it still needs your change.",
      done: { tone: "success", title: [name, "is saved"].join(" ") },
    });
  };

  /** One step of a candidate: a stage, the owner, a note, an offer or a rejection. A sample changes on this page only. */
  const step = (form: CandidateForm, plan: Plan | null, done: Notice, opened: boolean, part?: Part) => {
    if (busy) return;
    if (!myEmail) {
      setNotice({ tone: "error", title: "Nothing is saved", text: NO_VIEWER });
      return;
    }
    if (!plan) return;
    if (isSampleId(form.id)) {
      const next = afterPlan(form, plan);
      setSampleEdits({ ...sampleForms, candidates: sampleForms.candidates.map((f) => (f.id === next.id ? next : f)) });
      if (opened) setOpen(viewOf({ kind: "candidate", form: next }));
      if (part !== "note") setPanel(null);
      if (part === "note") setBoxVersion((n) => n + 1);
      setNotice({ ...done, text: [done.text, "Nothing is saved, because this is a sample."].filter(Boolean).join(" ") });
      return;
    }
    if (left <= 0) return;
    void write({ kind: "candidate", before: { kind: "candidate", form }, plan, what: ["The change to", form.name].join(" "), done, opened, part });
  };

  const author = (at: number): Author => ({ name: me?.name || myEmail, email: myEmail, now: at });
  /** The words after a move. A hire says when the opening is full, and the app closes nothing. */
  const movedNotice = (form: CandidateForm, to: Stage): Notice => {
    const job = openingById.get(form.opening);
    const hired = job && to === "hired" ? seatsOf(job, rows).hired + 1 : 0;
    const text = !job || to !== "hired" ? undefined
      : hired >= job.seats && job.seats > 0 ? ["The opening is full now:", [seatsText(job.seats, hired), "."].join(""), "Close it on its page when you want no more candidates."].join(" ")
        : ["The opening has", seatsText(job.seats, hired), "now."].join(" ").replace(" filled now", " seats filled now");
    return { tone: "success", title: to === "hired" ? [form.name, "is hired"].join(" ") : [form.name, "is in", stageOf(to).label, "now"].join(" "), text };
  };
  const current = open?.kind === "candidate" ? open.form : null;
  const onMove = (to: Stage) => {
    if (current) step(current, movePlan(current, to, Date.now()), movedNotice(current, to), true);
  };
  const onOwner = (p: Person | null) => {
    if (!current) return;
    step(current, ownerPlan(current, p),
      { tone: "success", title: p ? [current.name, "is now with", p.name || p.email].join(" ") : [current.name, "has no owner now"].join(" ") }, true, "owner");
  };
  const onNote = (d: NoteDraft) => {
    if (current) step(current, notePlan(current, d, today, author(Date.now())), { tone: "success", title: "The interview note is added" }, true, "note");
  };
  const onOffer = (d: OfferDraft) => {
    if (!current) return;
    step(current, offerPlan(current, d, today, author(Date.now())),
      { tone: "success", title: "The offer is recorded", text: ["The app sent nothing. Send the offer to", current.name, "from your own mail."].join(" ") }, true, "offer");
  };
  const onReject = (reason: string) => {
    if (!current) return;
    step(current, rejectPlan(current, reason, today, author(Date.now())),
      { tone: "success", title: [current.name, "is rejected"].join(" "), text: "The app sent nothing. Tell the candidate from your own mail or phone." }, true, "reject");
  };
  const onOpeningStatus = (to: OpeningStatus) => {
    if (open?.kind !== "opening" || busy || to === open.form.status) return;
    const form = open.form;
    const done: Notice = { tone: "success", title: [form.title, "is", openingStatusOf(to).label.toLowerCase(), "now"].join(" ") };
    if (sample) {
      const next = { ...form, status: to };
      setSampleEdits({ ...sampleForms, openings: sampleForms.openings.map((f) => (f.id === next.id ? next : f)) });
      setOpen(viewOf({ kind: "opening", form: next }));
      setNotice({ ...done, text: "Nothing is saved, because this is a sample." });
      return;
    }
    const plan = openingStatusPlan(form, to);
    if (!plan || !myEmail || left <= 0) return;
    void write({ kind: "opening", before: { kind: "opening", form }, plan, what: ["The change to", form.title].join(" "), done, opened: true });
  };

  /**
   * A card that a member drops in another lane. A plain step saves at once. An offer and a rejection open the page of
   * the candidate with their form, because each needs more words. A hire needs an offer first.
   */
  const onDrop = async (id: string, to: Stage) => {
    const row = rows.find((r) => r.id === id);
    const kind = row ? moveKind(row.stage, to) : "none";
    if (!row || kind === "none") return;
    if (kind === "offer" || kind === "reject") { void openCandidate(row, kind); return; }
    if (kind === "blocked") {
      setNotice({ tone: "error", title: [row.name, "has no offer yet"].join(" "), text: "Record the offer first, with the amount and the joining date. Then mark the candidate as hired." });
      return;
    }
    if (busy || left <= 0) {
      setNotice({ tone: "error", title: "The card did not move", text: busy ? "Another change still waits. Move the card after it." : "This page has sent its changes. Reload the page, then move the card." });
      return;
    }
    const sampleForm = sampleForms.candidates.find((f) => f.id === id);
    const record = records?.candidates.find((r) => String(r.id) === id);
    if (!sampleForm && !record) return;
    const at = openRun.current;
    // The card is off for other moves while the notes load. The write reads the candidate again and compares it.
    setBusy(true);
    let form: CandidateForm;
    try {
      form = sampleForm ?? await readCandidate(door, record as Row);
    } catch {
      setNotice({ tone: "error", title: "The card did not move", text: "The candidate did not load. Check the connection, then try again." });
      return;
    } finally {
      setBusy(false);
    }
    if (at !== openRun.current) {
      setNotice({ tone: "error", title: "The card did not move", text: ["You opened another page before", row.name, "loaded, so nothing is saved. Move the card again."].join(" ") });
      return;
    }
    step(form, movePlan(form, to, Date.now()), movedNotice(form, to), false);
  };

  // ── the header of the app: the page, or what is open and its actions ────────
  const actions = !open ? (
    page === "openings"
      ? <Button variant="primary" size="sm" icon="Plus" disabled={busy} onClick={() => startOpening(newOpening())}>New opening</Button>
      : <Button variant="primary" size="sm" icon="Plus" disabled={busy || !loaded} onClick={() => startCandidate()}>New candidate</Button>
  ) : open.mode === "edit" ? (
    <>
      <span role="status" className="hidden text-xs text-muted-foreground @[48rem]:inline">
        {slow ? "Approve the change in the card under the app" : picking ? "Waiting for the file" : dirty ? "Not saved yet" : ""}
      </span>
      <Button variant="primary" size="sm" icon="Check" loading={busy} disabled={picking || left <= 0} onClick={save}>
        {open.form.id ? "Save changes" : open.kind === "candidate" ? "Add the candidate" : "Add the opening"}
      </Button>
    </>
  ) : sample ? (
    open.kind === "opening"
      ? <Button variant="secondary" size="sm" icon="Plus" disabled={busy} onClick={() => startOpening(copyOfOpening(open.form))}>Copy to a new opening</Button>
      : null
  ) : myEmail ? (
    <Button variant="secondary" size="sm" icon="Pencil" disabled={busy} onClick={() => leave(() => setOpen({ ...open, mode: "edit" }))}>Edit</Button>
  ) : null;

  // ── the pieces of each page ────────────────────────────────────────────────
  const budgetView = left <= 1 ? (
    <Alert icon="Info">
      <div className="min-w-0">
        <AlertTitle>{left <= 0 ? "This page has sent its 5 changes" : "One more change fits on this page"}</AlertTitle>
        <AlertDescription>
          {left <= 0
            ? "Reload the page to make more changes. A reload drops any text and any file that is not saved, so copy the text first."
            : "Each change waits for your approval, and a page sends 5 at most. After the next one, reload the page to go on."}
        </AlertDescription>
      </div>
    </Alert>
  ) : null;

  const noticeView = notice ? (
    <Alert variant={notice.tone === "error" ? "destructive" : "default"} icon={notice.tone === "error" ? "TriangleAlert" : "CircleCheck"}>
      <div className="flex min-w-0 flex-1 items-start justify-between gap-2">
        <div className="min-w-0">
          <AlertTitle>{notice.title}</AlertTitle>
          {notice.text ? <AlertDescription>{notice.text}</AlertDescription> : null}
        </div>
        <Button variant="ghost" size="icon-sm" icon="X" aria-label="Close the message" onClick={() => setNotice(null)} />
      </div>
    </Alert>
  ) : null;

  const cappedView = capped.map((what) => (
    <Alert key={what} icon="Info">
      <div className="min-w-0">
        <AlertTitle>{["Only the first 2,000", what, "show"].join(" ")}</AlertTitle>
        <AlertDescription>{["The app holds more", what, "than one page reads. The counts, the seats, the tiles and the search cover these 2,000 only. A new record can be outside them, so it can be missing from the lists."].join(" ")}</AlertDescription>
      </div>
    </Alert>
  ));

  const head = (
    <>
      {/* New is off while a write runs, so the list says why. */}
      {busy && !door.sample ? (
        <p role="status" className="text-xs text-muted-foreground">{slow ? "Approve the change in the card under the app. New is off until then." : waiting ? "Saving the change" : "Reading the records. New is off until they load."}</p>
      ) : null}
      {budgetView}
      {noticeView}
      {failed ? (
        <Alert variant="destructive" icon="TriangleAlert">
          <div className="flex min-w-0 flex-1 flex-wrap items-center justify-between gap-2">
            <div className="min-w-0">
              <AlertTitle>The candidates did not load</AlertTitle>
              <AlertDescription>{failed} Check the connection, then try again.</AlertDescription>
            </div>
            <Button variant="secondary" size="sm" icon="RotateCw" onClick={() => void load()}>Try again</Button>
          </div>
        </Alert>
      ) : null}
      {cappedView}
      {showSamples ? (
        <Alert icon="Sparkles">
          <div className="flex min-w-0 flex-1 flex-col gap-2 @[48rem]:flex-row @[48rem]:items-center @[48rem]:justify-between">
            <div className="min-w-0">
              <AlertTitle>These are sample openings and candidates</AlertTitle>
              <AlertDescription>Open one to move it, add a note, make an offer or reject it. Nothing in a sample is saved, and your first opening takes their place.</AlertDescription>
            </div>
            <div className="flex shrink-0 gap-2">
              <Button variant="ghost" size="sm" onClick={() => setSamplesHidden(true)}>Hide samples</Button>
            </div>
          </div>
        </Alert>
      ) : null}
    </>
  );

  const loading = (
    <div className="flex flex-col gap-4" aria-busy="true" aria-label="Loading the candidates">
      <div className="grid grid-cols-2 gap-3 @[64rem]:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-20" />)}</div>
      <Skeleton className="h-9" />
      <Skeleton className="h-64" />
    </div>
  );

  const ownerText = (r: CandidateRow) => (r.owner ? r.ownerName || r.owner : "Nobody yet");
  const stuckBadge = (r: CandidateRow) => (isStuck(r, now)
    ? <Badge variant="destructive">{[daysText(daysInStage(r.stageSince, now) ?? 0), "here"].join(" ")}</Badge> : null);

  /** The candidates of one list. `stage` adds the badge of the stage, for a list that mixes them. */
  const listOf = (list: CandidateRow[], label: string, stage: boolean) => (
    <ul className="flex flex-col divide-y divide-border rounded-xl border border-border bg-card" aria-label={label}>
      {list.map((r) => (
        <li key={r.id}>
          <button type="button" onClick={() => void openCandidate(r)}
            className="flex w-full items-start justify-between gap-3 px-3 py-3 text-left hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring">
            <span className="flex min-w-0 flex-col gap-0.5">
              <span className="flex flex-wrap items-center gap-2 text-sm font-medium text-foreground">
                {r.name || "No name yet"}
                {r.sample ? <Badge variant="outline">Sample</Badge> : null}
              </span>
              <span className="text-xs text-muted-foreground">{[jobOf(r), ownerText(r)].join(" · ")}</span>
              {isStuck(r, now) ? null : <span className="text-xs text-muted-foreground">{joiningText(r) || stageText(r, now)}</span>}
            </span>
            <span className="flex shrink-0 flex-col items-end gap-1">
              {stage ? <Badge variant={stageOf(r.stage).badge}>{stageOf(r.stage).label}</Badge> : null}
              {stuckBadge(r)}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );

  const lanes = STAGES.filter((s) => s.id !== "rejected" || withRejected).map((s) => {
    const all = shown.filter((r) => r.stage === s.id);
    return { ...s, all, cards: all.slice(0, STAGE_CARDS) };
  });
  const cut = lanes.filter((l) => l.all.length > STAGE_CARDS);

  /** The pipeline: a board by stage on a wide page, and a list by stage on a phone. */
  const board = (
    <>
      {cut.length ? (
        <p className="text-xs text-muted-foreground">
          {["The page shows the first", STAGE_CARDS, "of a stage:", cut.map((l) => [l.label, "has", l.all.length].join(" ")).join(", "), "in all. Search or filter to see the rest."].join(" ").replace(", in all", " in all")}
        </p>
      ) : null}
      <div className="hidden @[64rem]:block">
        <KanbanBoard
          columns={lanes.map((l) => ({ id: l.id, title: l.label, tone: l.tone }))}
          items={lanes.flatMap((l) => l.cards).map((r) => ({ ...r, title: r.name }))}
          columnOf={(r) => r.stage}
          onItemClick={(r) => void openCandidate(r)}
          onMove={(id, to) => void onDrop(String(id), to as Stage)}
          emptyLabel="Nobody"
          renderCard={(r) => (
            <span className="flex min-w-0 flex-col gap-1">
              <span className="break-words text-sm font-medium text-foreground">{r.name || "No name yet"}</span>
              <span className="truncate text-xs text-muted-foreground">{jobOf(r)}</span>
              <span className="truncate text-xs text-muted-foreground">{ownerText(r)}</span>
              <span className="flex flex-wrap items-center gap-1">
                {stuckBadge(r) ?? <span className="text-xs text-muted-foreground">{joiningText(r) || stageText(r, now)}</span>}
                {r.sample ? <Badge variant="outline">Sample</Badge> : null}
              </span>
            </span>
          )}
        />
      </div>
      <div className="flex flex-col gap-4 @[64rem]:hidden">
        {lanes.filter((l) => l.cards.length).map((l) => (
          <section key={l.id} className="flex flex-col gap-2" aria-label={l.label}>
            <h3 className="flex items-center gap-2 text-sm font-medium text-foreground">
              {l.label}
              <span className="text-xs tabular-nums text-muted-foreground">{l.all.length}</span>
            </h3>
            {listOf(l.cards, [l.label, "candidates"].join(" "), false)}
          </section>
        ))}
      </div>
    </>
  );

  const tiles = (
    <div className="grid grid-cols-2 gap-3 @[64rem]:grid-cols-4">
      <StatTile label="In progress" icon="Users" value={summary.active} hint={summary.fresh ? [summary.fresh, "in Applied"].join(" ") : "Nobody new"} />
      <StatTile label="Too long in a stage" icon="AlarmClock" value={summary.stuck} hint={summary.stuck ? "Move them on" : "Nobody waits too long"} />
      <StatTile label="Offers out" icon="FileText" value={summary.offers} hint={summary.offers ? "Waiting for an answer" : "No offer now"} />
      <StatTile label="Seats filled" icon="Users" value={[summary.filled, summary.seats].join(" of ")} hint={["In", plural(summary.openings, "open opening", "open openings")].join(" ")} />
    </div>
  );

  const rejectedCount = rows.filter((r) => r.stage === "rejected").length;
  const filterBar = (
    <FilterBar
      search={q}
      onSearchChange={setQ}
      searchPlaceholder="Search candidates"
      filters={[
        {
          id: "opening", label: "Opening", value: openingFilter, onChange: setOpeningFilter,
          options: [{ value: ANY, label: "Any opening" }, ...[...openings].sort((a, b) => a.title.localeCompare(b.title)).map((o) => ({ value: o.id, label: openingName(o) }))],
        },
        { id: "stuck", label: "Too long in a stage", active: stuckOnly, count: base.filter((r) => isStuck(r, now)).length },
        ...(page === "pipeline" ? [{ id: "rejected", label: "Show rejected", active: withRejected, count: rejectedCount }] : []),
      ]}
      onFilterToggle={(id) => { if (id === "stuck") setStuckOnly((v) => !v); if (id === "rejected") setWithRejected((v) => !v); }}
      sort={{ options: [{ id: "longest", label: "Longest in the stage" }, { id: "newest", label: "Newest" }, { id: "name", label: "Name" }], value: sort, onChange: setSort }}
    />
  );
  const noMatch = (what: string) => (
    <EmptyState icon="SearchX" title={["No", what, "matches"].join(" ")} description="Change the search or the filters."
      action={<Button variant="secondary" size="sm" onClick={clearFilters}>Clear the filters</Button>} />
  );
  const samplesButton = !real.length && !realOpenings.length && samplesHidden
    ? <Button variant="ghost" size="sm" onClick={() => setSamplesHidden(false)}>Show the samples</Button> : null;

  const pipelinePage = (
    <>
      {rows.length ? tiles : null}
      {rows.length ? (
        <>
          {filterBar}
          {shown.length ? (lanes.some((l) => l.cards.length) ? board : (
            <EmptyState icon="UserX" title="Each match is rejected" description="The pipeline leaves out the rejected candidates."
              action={<Button variant="secondary" size="sm" onClick={() => setWithRejected(true)}>Show rejected</Button>} />
          )) : noMatch("candidate")}
        </>
      ) : failed ? null : (
        <EmptyState icon="Users" title="No candidates yet"
          description={realOpenings.length ? "Add each person who applies, with the resume and the opening. Then move them from stage to stage." : "Start with an opening: the job, the place and the seats. Then add each person who applies."}
          action={(
            <div className="flex flex-wrap justify-center gap-2">
              {samplesButton}
              {realOpenings.length
                ? <Button variant="primary" size="sm" icon="Plus" disabled={busy} onClick={() => startCandidate()}>New candidate</Button>
                : <Button variant="primary" size="sm" icon="Plus" disabled={busy} onClick={() => startOpening(newOpening())}>New opening</Button>}
            </div>
          )} />
      )}
    </>
  );

  const minePage = mine.length ? (
    <>
      {filterBar}
      {shown.length ? listOf(shown, "My candidates", true) : noMatch("candidate")}
    </>
  ) : failed ? null : myEmail ? (
    <EmptyState icon="User" title="No candidate is yours" description="A candidate shows here when you are the owner, until the hire or the rejection. Open one in the pipeline and assign it to you." />
  ) : (
    <EmptyState icon="User" title="The app cannot tell who you are" description="So it cannot show your candidates. Open the app again from Metorite." />
  );

  const late = (o: OpeningRow) => o.status === "open" && isDay(o.targetDate) && o.targetDate < today && !seatsOf(o, rows).full;
  const openingBadges = (o: OpeningRow) => (
    <span className="flex flex-wrap items-center justify-end gap-1">
      {seatsOf(o, rows).full ? <Badge variant="default">Full</Badge> : null}
      <Badge variant={openingStatusOf(o.status).badge}>{openingStatusOf(o.status).label}</Badge>
    </span>
  );
  const placeOf = (o: OpeningRow) => [o.team, o.location].filter(Boolean).join(" · ") || "No team and no location";
  const openingsPage = openings.length ? (
    <>
      <FilterBar
        search={q}
        onSearchChange={setQ}
        searchPlaceholder="Search openings"
        filters={[{
          id: "status", label: "Status", value: openingStatus, onChange: setOpeningStatus,
          options: [{ value: ANY, label: "Any status" }, ...OPENING_STATUSES.map((s) => ({ value: s.id as string, label: s.label }))],
        }]}
        sort={{ options: [{ id: "target", label: "Fill by" }, { id: "title", label: "Job title" }], value: openingSort, onChange: setOpeningSort }}
      />
      {shownOpenings.length ? (
        <>
          <ul className="flex flex-col divide-y divide-border rounded-xl border border-border bg-card @[64rem]:hidden" aria-label="Openings">
            {shownOpenings.map((o) => (
              <li key={o.id}>
                <button type="button" onClick={() => openOpening(o.id)}
                  className="flex w-full items-start justify-between gap-3 px-3 py-3 text-left hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring">
                  <span className="flex min-w-0 flex-col gap-0.5">
                    <span className="flex flex-wrap items-center gap-2 text-sm font-medium text-foreground">{o.title}{o.sample ? <Badge variant="outline">Sample</Badge> : null}</span>
                    <span className="text-xs text-muted-foreground">{placeOf(o)}</span>
                    <span className="text-xs text-muted-foreground">{[seatsText(o.seats, seatsOf(o, rows).hired), [seatsOf(o, rows).active, "in progress"].join(" ")].join(" · ")}</span>
                    <span className={late(o) ? "text-xs font-medium text-destructive" : "text-xs text-muted-foreground"}>{o.targetDate ? ["Fill by", dayText(o.targetDate)].join(" ") : "No day to fill it by"}</span>
                  </span>
                  <span className="shrink-0">{openingBadges(o)}</span>
                </button>
              </li>
            ))}
          </ul>
          <div className="hidden @[64rem]:block">
            <DataTable
              pageSize={15}
              filterable={false}
              onRowClick={(row) => openOpening(String((row as Row).id))}
              columns={[
                {
                  key: "title", header: "Opening", minWidth: "16rem",
                  cell: ({ row }: { row: OpeningRow }) => (
                    <span className="flex min-w-0 flex-col gap-0.5">
                      {/* The title is the keyboard way into the row: the click of a table row reaches no key. */}
                      <button type="button" onClick={(e) => { e.stopPropagation(); openOpening(row.id); }}
                        className="rounded-sm text-left font-medium text-foreground hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
                        {row.title}
                      </button>
                      <span className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">{placeOf(row)}{row.sample ? <Badge variant="outline">Sample</Badge> : null}</span>
                    </span>
                  ),
                },
                { key: "seats", header: "Seats", nowrap: true, cell: ({ row }: { row: OpeningRow }) => <span className="tabular-nums text-foreground">{seatsText(row.seats, seatsOf(row, rows).hired)}</span> },
                { key: "active", header: "In progress", nowrap: true, cell: ({ row }: { row: OpeningRow }) => <span className="tabular-nums text-foreground">{seatsOf(row, rows).active}</span> },
                { key: "targetDate", header: "Fill by", nowrap: true, cell: ({ row }: { row: OpeningRow }) => <span className={late(row) ? "font-medium text-destructive" : "text-foreground"}>{dayText(row.targetDate) || "No day"}</span> },
                { key: "status", header: "Status", nowrap: true, cell: ({ row }: { row: OpeningRow }) => <span className="inline-flex">{openingBadges(row)}</span> },
              ]}
              data={shownOpenings as unknown as Row[]}
            />
          </div>
        </>
      ) : noMatch("opening")}
    </>
  ) : failed ? null : (
    <EmptyState icon="Briefcase" title="No openings yet" description="An opening is one job in one place, with its seats and the day to fill it by. Each candidate belongs to one."
      action={<div className="flex flex-wrap justify-center gap-2">{samplesButton}<Button variant="primary" size="sm" icon="Plus" disabled={busy} onClick={() => startOpening(newOpening())}>New opening</Button></div>} />
  );

  const listPage = records === null ? loading : (
    <div className="flex flex-col gap-4">
      {head}
      {page === "openings" ? openingsPage : page === "mine" ? minePage : pipelinePage}
    </div>
  );

  const block = !myEmail ? NO_VIEWER : null;
  const pick = { door, picking, pickError, onPick: pickFile, onSkipPick: dropPick };
  const problems = !open || !tried ? {} : open.kind === "candidate" ? candidateProblems(open.form) : openingProblems(open.form);
  const editing = !!open && open.mode === "edit";
  const detailPage = open ? (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Button variant="ghost" size="sm" icon="ArrowLeft"
          onClick={() => leave(() => setOpen(open.mode === "edit" && open.form.id && open.before
            ? viewOf({ kind: open.kind, form: open.before } as Shown) : null))}>
          {editing && open.form.id ? ["Back to the", open.kind].join(" ") : page === "mine" ? "My candidates" : page === "openings" ? "All openings" : "The pipeline"}
        </Button>
        <span className={editing ? "text-xs text-muted-foreground @[48rem]:hidden" : "text-xs text-muted-foreground"} role="status">
          {slow ? "Approve the change in the card under the app" : ""}
        </span>
      </div>
      {leaving ? (
        <Alert icon="TriangleAlert">
          <div className="flex min-w-0 flex-1 flex-col gap-2 @[48rem]:flex-row @[48rem]:items-center @[48rem]:justify-between">
            <div className="min-w-0">
              <AlertTitle>{editing ? "Leave without saving?" : "Leave without adding your text?"}</AlertTitle>
              <AlertDescription>
                {editing ? "Your changes are not saved, and they are lost when you leave. So is a file that still uploads."
                  : "The text that you typed on this page is not saved, and it is lost when you leave."}
              </AlertDescription>
            </div>
            <div className="flex shrink-0 flex-wrap gap-2">
              <Button variant="ghost" size="sm" onClick={() => setLeaving(null)}>{editing ? "Keep editing" : "Keep writing"}</Button>
              <Button variant="destructive" size="sm" onClick={() => { const then = leaving; setLeaving(null); then?.(); }}>Leave and lose the changes</Button>
            </div>
          </div>
        </Alert>
      ) : null}
      {budgetView}
      {noticeView}
      {editing || sample ? null : cappedView}
      {open.kind === "candidate" ? (
        open.mode === "edit" ? (
          <CandidateEditor {...pick} form={open.form} problems={problems} busy={busy} choices={choices} openings={openingChoices(realOpenings, open.before?.opening ?? "")}
            onChange={(change) => setOpen((o) => (o?.kind === "candidate" ? { ...o, form: change(o.form) } : o))} />
        ) : (
          <CandidateView key={open.form.id} form={open.form} opening={openingById.get(open.form.opening) ?? null}
            seats={openingById.has(open.form.opening) ? seatsOf(openingById.get(open.form.opening) as OpeningRow, rows) : { hired: 0, full: false }}
            sample={sample} now={now} door={door} me={{ name: me?.name ?? "", email: myEmail }} choices={choices} busy={busy}
            canWrite={sample || left > 0} block={block} panel={panel} version={boxVersion}
            onPanel={setPanel} onMove={onMove} onOwner={onOwner} onNote={onNote} onOffer={onOffer} onReject={onReject}
            onOpening={(id) => leave(() => openOpening(id))} onDraft={onDraft} />
        )
      ) : open.mode === "edit" ? (
        <OpeningEditor {...pick} form={open.form} problems={problems} busy={busy}
          onChange={(change) => setOpen((o) => (o?.kind === "opening" ? { ...o, form: change(o.form) } : o))} />
      ) : (
        <OpeningView key={open.form.id} form={open.form} seats={seatsOf({ id: open.form.id ?? "", seats: Number(open.form.seats) || 0 }, rows)}
          candidates={rows.filter((r) => r.opening === open.form.id)} sample={sample} now={now} door={door} busy={busy} canWrite={sample || left > 0} block={block}
          onStatus={onOpeningStatus} onCandidate={(r) => void openCandidate(r)} onAdd={() => startCandidate(open.form.id)} />
      )}
    </div>
  ) : null;

  const openTitle = !open ? undefined : open.form.id
    ? [open.kind === "candidate" ? open.form.name : open.form.title, sample ? "(sample)" : ""].filter(Boolean).join(" ")
    : open.kind === "candidate" ? "New candidate" : "New opening";

  return (
    <AppShell
      title="Hiring"
      nav={[
        { id: "pipeline", label: "Pipeline", icon: "Columns3", meta: active.length ? String(active.length) : undefined },
        { id: "mine", label: "Mine", icon: "User", meta: mine.length ? String(mine.length) : undefined },
        { id: "openings", label: "Openings", icon: "Briefcase", meta: summary.openings ? String(summary.openings) : undefined },
      ]}
      active={page}
      onNavigate={(id) => leave(() => { setOpen(null); setPage(id as PageId); clearFilters(); })}
      pageTitle={openTitle}
      actions={actions}
    >
      {() => (open ? detailPage : listPage)}
    </AppShell>
  );
}
