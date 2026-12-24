import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";

import {
  Alert, AlertDescription, AlertTitle, AppShell, Button, DataTable, EmptyState, FilterBar, Skeleton, useChangesLeft, useMe,
} from "@cc/ui/blocks";
import type { PickedFile, Row, StudioDataDoor } from "@cc/ui/blocks";

import {
  MAX_FILES, MAX_NEW_PHOTOS, NO_VIEWER, afterPlan, askedCode, boxOf, changeDone, changePlan, changedSince, checkOf, clearBox, copyOf, createdId, distinct, draftOf, draftProblems,
  earlyText, editFormOf, editProblems, fitBoxes, goneText, hasRoom, linesOf, movedOn, nameOf, newKey, newSurvey, nextAt, noBoxes, realWork, relocked, savePlan, searched, settle, settledBoxes, staleNotice,
  surveyFormOf, surveyRowOf, surveyorChoices, takes, typedIn, viewerEmail, withLostFile, workCount, workText,
  type Action, type Author, type Boxes, type Checked, type Draft, type EditForm, type Notice, type Plan, type Sent, type Settled, type SurveyForm, type SurveyRow, type Work,
} from "./data";
import { SurveyEditor } from "./editor";
import { FIRST_SAVE_TEXT, READ_FAILED, sendOnce, type LostWrites } from "./lost";
import { MySurveysPage, NeedsActionPage, RowBadges, SurveyButton, oneLine, progressText, waitingOn, type OpenProblem, type PageProps } from "./pages";
import { isSampleId, sampleForms, sampleRows } from "./samples";
import { isLate, isLive, isoDay, lateText, mySurveys, nearDay, newCode, plural } from "./surveying";
import { SurveyView, type Panel } from "./view";
import type { Tab } from "./work";

/** The store refuses each other type. */
const FILE_TYPES = "image/*,.pdf";
/** The page of an app takes this many files before it loads again. */
const PICKS_PER_PAGE = 20;
const OPEN_PAGES = 20;
const PAGES = 5;
const LINES_READ = 100;
/** The pause between two pages of one long read. */
const PACE_MS = 80;
/** The largest offset of a read of the store. */
const MAX_OFFSET = 10_000;
const PHONE_ROWS = 100;
/** A list older than this is read again when the member comes back to it. */
const STALE_MS = 30_000;
/** A second tap after a change never takes a step that nobody read. */
const REST_MS = 900;

type Filter = { field: string; op: string; value: unknown }[];
const is = (field: string, value: string): Filter => [{ field, op: "eq", value }];
type Pages = { rows: Row[]; more: boolean };

/** The rows of one list, page by page. One more read of one row tells if the store holds more. Null when `current` says that a newer read started. */
async function readPages(door: StudioDataDoor, object: string, filter: Filter, sort: { field: string; dir: "asc" | "desc" }, pages: number, current: () => boolean): Promise<Pages | null> {
  const out: Row[] = [];
  const read = (limit: number, offset: number) => door.read({ action: `object:${object}.list`, args: { filter, sort, limit, offset } });
  for (let page = 0; page < pages; page += 1) {
    const rows = await read(100, page * 100);
    if (!current()) return null;
    out.push(...rows);
    // The page refuses a screen that makes more than 20 calls in a second, so a long list reads at an even pace.
    await new Promise((next) => setTimeout(next, PACE_MS));
    if (!current()) return null;
    if (rows.length < 100) return { rows: distinct(out), more: false };
  }
  return { rows: distinct(out), more: (await read(1, pages * 100)).length > 0 };
}

/** The list holds the newest closed surveys only, so it cannot count them. */
async function countOf(door: StudioDataDoor, status: "accepted" | "cancelled"): Promise<number> {
  const row = (await door.read({ action: "object:survey.aggregate", args: { filter: is("status", status), group_by: null, measures: [{ op: "count" }] } }))[0];
  const count = (row?.total as { count?: unknown } | undefined)?.count;
  if (typeof count !== "number") throw new Error("The surveys that are over could not be counted.");
  return count;
}

/** `survey` and `position` are hot, so a long history opens too. */
function readLines(door: StudioDataDoor, id: string, offset: number): Promise<Row[]> {
  return door.read({ action: "object:survey_line.list", args: { filter: is("survey", id), sort: { field: "position", dir: "desc" }, limit: LINES_READ, offset } });
}

interface Fresh {
  record: Row;
  checks: Row[];
  form: SurveyForm;
}

async function readSurvey(door: StudioDataDoor, id: string): Promise<Fresh | null> {
  const rowsOf = async (object: string): Promise<Row[]> => {
    const read = await readPages(door, object, is("survey", id), { field: "position", dir: "asc" }, PAGES, () => true);
    return read?.rows ?? [];
  };
  const get = async (): Promise<Row | null> => {
    try {
      return (await door.read({ action: "object:survey.get", args: { id } })).find((r) => String(r?.id) === id) ?? null;
    } catch (e) {
      // The door says that a record is gone in words only. Any other failure is a failed read.
      if (e instanceof Error && /record is gone/i.test(e.message)) return null;
      throw e;
    }
  };
  // The survey comes first, then its rows. A line that is newer than the survey means that it moved in between, so all of it is read again.
  for (let turn = 0; ; turn += 1) {
    const before = await get();
    if (!before) return null;
    const [checks, readings, photos, lines] = await Promise.all([rowsOf("survey_check"), rowsOf("survey_reading"), rowsOf("survey_photo"), readLines(door, id, 0)]);
    const newest = lines[0]?.position;
    if (turn >= 2 || typeof newest !== "number" || newest <= Number(before.line_count ?? 0)) return { record: before, checks, form: surveyFormOf(before, { checks, readings, photos, lines }) };
  }
}

type Open =
  | { mode: "view"; form: SurveyForm; panel: Panel | null; end?: boolean }
  | { mode: "edit"; edit: EditForm; before: EditForm; survey: SurveyForm | null; copied: boolean };

const viewOf = (form: SurveyForm): Open => ({ mode: "view", form, panel: null });
const openId = (o: Open | null): string | undefined => (!o ? undefined : o.mode === "view" ? o.form.id : o.survey?.id);

/** The words of a write that did not land, with the next step. */
function notSaved(message: string | undefined, what: string): Notice {
  const title = `${what} is not saved`;
  if (/declined/i.test(message ?? "")) return { tone: "error", title, text: "You declined the change. Do it again when you are ready." };
  if (/survey number already/i.test(message ?? "")) return { tone: "error", title, text: "Its number was taken, so the page made a new one. Save it again." };
  return { tone: "error", title, text: `${message ?? "The change did not go through."} Try again.` };
}

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/** Brings a result or a question into view: on a phone the button of the press can be far below it. The focus stays where it is. */
function InView({ on, children }: { on: unknown; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    box.current?.scrollIntoView({ block: "nearest", behavior: "instant" });
  }, [on]);
  return <div ref={box} className="scroll-mt-4">{children}</div>;
}

type PageId = "mine" | "lead" | "surveys";
type Show = "open" | "late" | "review" | "problems" | "accepted" | "cancelled" | "all";
const BACK: Record<PageId, string> = { mine: "My surveys", lead: "Needs action", surveys: "All surveys" };

export default function Screen({ door }: { door: StudioDataDoor }) {
  const me = useMe();
  const myEmail = viewerEmail(me);
  const [now, setNow] = useState(() => Date.now());
  const today = isoDay(now);

  const [records, setRecords] = useState<Row[] | null>(null);
  // The rows of each open problem, over all surveys.
  const [troubles, setTroubles] = useState<Row[]>([]);
  // True when the open problems did not load, and the surveys did.
  const [noProblems, setNoProblems] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  // True after the first read that worked. Before it, New stays off.
  const [loaded, setLoaded] = useState(false);
  // How many surveys of each closed status the store holds. The list shows the newest ones only.
  const [closed, setClosed] = useState({ accepted: 0, cancelled: 0 });
  // True when the store holds more than one read takes.
  const [capped, setCapped] = useState({ open: false, closed: false, problems: false });
  const [page, setPage] = useState<PageId>("mine");
  const [open, setOpen] = useState<Open | null>(null);
  const [tab, setTab] = useState<Tab>("checklist");
  // The words of a survey that loads now, so a click shows at once that it worked.
  const [opening, setOpening] = useState<string | null>(null);
  // The form that the member tried to send, so its problems show.
  const [tried, setTried] = useState<"edit" | { action: Action; item: string } | null>(null);
  // The work and the text that no save took yet. `held` is the newest one at once, so two quick presses both count.
  const [boxes, showBoxes] = useState<Boxes>(noBoxes);
  const held = useRef(boxes);
  const setBoxes = (next: Boxes | ((b: Boxes) => Boxes)) => {
    held.current = typeof next === "function" ? next(held.current) : next;
    showBoxes(held.current);
  };
  // True when the page refused a change of the work, because one save cannot take more.
  const [full, setFull] = useState(false);
  const [busy, setBusy] = useState(false);
  const [resting, setResting] = useState(false);
  const [samplesHidden, setSamplesHidden] = useState(false);
  const [samples, setSamples] = useState<SurveyForm[] | null>(null);
  const [leaving, setLeaving] = useState<null | (() => void)>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [loadingOlder, setLoadingOlder] = useState(false);
  // The save waits for the file, so a survey never goes without its photo.
  const [picking, setPicking] = useState(false);
  const [pickError, setPickError] = useState<string | null>(null);
  // A pick that the member skipped or left has an older number, and its file is dropped.
  const pickRun = useRef(0);
  const picks = useRef(0);
  // A write that ends later reads it here, because its own `picking` is of the click.
  const uploading = useRef(false);
  // A survey that loads after the member went on has an older number, and it does not open.
  const openRun = useRef(0);
  const loadRun = useRef(0);
  const countRun = useRef(0);
  const loadedAt = useRef(0);
  const loadingNow = useRef(false);
  // True until the first read chose the page: a surveyor starts on My surveys, and a lead with no survey on Needs action.
  const choosing = useRef(true);
  // State changes at the next draw only, so a double click needs this.
  const working = useRef(false);
  const { left, card: slow } = useChangesLeft(door, busy);
  const lost = useRef<LostWrites>(new Map());
  const sent = useRef<Map<string, Sent[]>>(new Map());
  const run = (plan: Plan, key: string) => sendOnce(door, lost.current, key, plan, ["code", "site", "added_by_email"], (records ?? []).map((r) => String(r.id)));

  const [q, setQ] = useState("");
  // The number that a member asked for and that no survey has.
  const [missed, setMissed] = useState<string | null>(null);
  const [show, setShow] = useState<Show>("open");
  const [sort, setSort] = useState("day");
  const [phoneRows, setPhoneRows] = useState(PHONE_ROWS);

  // The clock moves each minute, so a page that stays open over midnight stays right.
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 60_000);
    return () => clearInterval(t);
  }, []);

  /** Count the closed surveys again. A slow count never replaces a newer one. */
  const recount = useCallback(async (): Promise<void> => {
    countRun.current += 1;
    const at = countRun.current;
    const accepted = await countOf(door, "accepted");
    const cancelled = await countOf(door, "cancelled");
    if (at === countRun.current) setClosed({ accepted, cancelled });
  }, [door]);

  const load = useCallback(async (): Promise<void> => {
    loadRun.current += 1;
    const at = loadRun.current;
    const current = () => at === loadRun.current;
    loadingNow.current = true;
    try {
      // The oldest day comes first, so a list that is cut keeps the late ones and today.
      const work = await readPages(door, "survey", is("work", "open"), { field: "day", dir: "asc" }, OPEN_PAGES, current);
      const over = work && await readPages(door, "survey", is("work", "closed"), { field: "day", dir: "desc" }, PAGES, current);
      if (!work || !over) return;
      // Each survey with an open problem, also one that was accepted long ago, and then the problems themselves. When this
      // read fails, the lists of surveys still show.
      const none: Pages = { rows: [], more: false };
      let [risky, items]: (Pages | null)[] = [none, none];
      let missing = false;
      try {
        risky = await readPages(door, "survey", [{ field: "open_problems", op: "gt", value: 0 }], { field: "day", dir: "desc" }, PAGES, current);
        items = risky && await readPages(door, "survey_check", [{ field: "state", op: "in", value: ["problem", "needs note"] }], { field: "position", dir: "asc" }, PAGES, current);
      } catch {
        missing = true;
      }
      if (!risky || !items) return;
      await recount();
      if (!current()) return;
      setNoProblems(missing);
      loadingNow.current = false;
      loadedAt.current = Date.now();
      setCapped({ open: work.more, closed: over.more, problems: risky.more || items.more });
      // A survey that moved between two reads is in both. The later read is the right one.
      const all = distinct([...work.rows, ...over.rows, ...risky.rows]);
      setRecords(all);
      setTroubles(items.rows);
      setLoaded(true);
      setFailed(null);
      if (choosing.current) {
        choosing.current = false;
        const mine = mySurveys(all.map(surveyRowOf), myEmail, isoDay(Date.now()));
        if (all.length && !mine.todo.length && !mine.coming.length && !mine.waiting.length) setPage("lead");
      }
    } catch (e) {
      if (!current()) return;
      loadingNow.current = false;
      setFailed(e instanceof Error && e.message ? e.message : "The surveys did not load.");
      setRecords((r) => r ?? []);
    }
  }, [door, recount, myEmail]);
  useEffect(() => {
    void load();
  }, [load]);

  const surveyOf = (row: Row): string => String((row.survey as { id?: unknown } | null)?.id ?? row.survey ?? "");
  /** A read that runs now can hold the old survey, so it starts again. */
  const patch = (id: string, read: Fresh | null) => {
    setRecords((all) => (!all ? all : read ? distinct([...all, read.record]) : all.filter((r) => String(r.id) !== id)));
    setTroubles((all) => [...all.filter((r) => surveyOf(r) !== id), ...(read?.checks ?? []).filter((r) => r.state === "problem" || r.state === "needs note").map((r) => ({ ...r, survey: { id } }))]);
    if (loadingNow.current) void load();
    else recount().catch(() => setFailed("The number of closed surveys did not load."));
  };

  // A success notice closes after 6 s. An error stays until the next action.
  useEffect(() => {
    if (notice?.tone !== "success") return;
    const t = setTimeout(() => setNotice(null), 6000);
    return () => clearTimeout(t);
  }, [notice]);
  useEffect(() => {
    if (!resting) return;
    const t = setTimeout(() => setResting(false), REST_MS);
    return () => clearTimeout(t);
  }, [resting]);

  const real = useMemo(() => (records ?? []).map((r) => surveyRowOf(r)), [records]);
  const showSamples = records !== null && !failed && real.length === 0 && !samplesHidden;
  const sampleSet = useMemo(() => samples ?? sampleForms(now, me), [samples, now, me]);
  const rows = useMemo(() => (showSamples ? sampleRows(sampleSet) : real), [showSamples, sampleSet, real]);
  const problems = useMemo((): OpenProblem[] => {
    const open = rows.filter((r) => r.openProblems > 0 && r.status !== "cancelled").sort((a, b) => b.day.localeCompare(a.day));
    return open.map((survey) => ({
      survey, checks: showSamples ? (sampleSet.find((f) => f.id === survey.id)?.checks ?? []).filter((c) => c.answer === "problem" && !c.solvedNote) : troubles.filter((t) => surveyOf(t) === survey.id).map(checkOf),
    })).filter((p) => p.checks.length);
  }, [rows, showSamples, sampleSet, troubles]);
  const choices = useMemo(() => surveyorChoices(real, me), [real, me]);
  const counts = useMemo(() => waitingOn(rows, myEmail, today, problems), [rows, myEmail, today, problems]);
  const summary = useMemo(() => {
    const of = (status: string) => rows.filter((r) => r.status === status).length;
    const accepted = showSamples ? of("accepted") : closed.accepted;
    const cancelled = showSamples ? of("cancelled") : closed.cancelled;
    const live = rows.filter(isLive).length;
    return { open: live, late: rows.filter((r) => isLate(r, today)).length, review: of("in review"), problems: problems.length, accepted, cancelled, all: live + accepted + cancelled };
  }, [rows, showSamples, closed, today, problems]);

  const matches = useMemo(() => searched(rows, q), [rows, q]);
  const shown = useMemo(() => {
    const risky = new Set(problems.map((p) => p.survey.id));
    const list = matches.filter((r) => (show === "all" || (show === "open" ? isLive(r) : show === "late" ? isLate(r, today) : show === "review" ? r.status === "in review" : show === "problems" ? risky.has(r.id) : r.status === show)));
    // The closed ones read the newest first, and the others read the next one first.
    const back = show === "accepted" || show === "cancelled" || show === "all" || show === "problems" ? -1 : 1;
    return [...list].sort((a, b) => (sort === "site" ? a.site.localeCompare(b.site) : 0) || back * a.day.localeCompare(b.day) || a.code.localeCompare(b.code));
  }, [matches, show, sort, today, problems]);

  // ── open and leave ─────────────────────────────────────────────────────────
  const survey = open?.mode === "view" ? open.form : null;
  const sample = isSampleId(openId(open));
  const dirty = open?.mode === "edit" && !same(open.edit, open.before);
  const drafting = !!survey && typedIn(boxes, survey).length > 0;

  /** Stop the wait for a file. It reaches no survey, also when the upload ends later. */
  const dropPick = () => {
    pickRun.current += 1;
    uploading.current = false;
    setPicking(false);
    setPickError(null);
  };

  /** Start on another survey or page. Each load and each pick of before is out of date now. */
  const turn = () => {
    openRun.current += 1;
    dropPick();
    setTried(null);
    setBoxes(noBoxes());
    setFull(false);
    setTab("checklist");
    setOpening(null);
    setLoadingOlder(false);
    setMissed(null);
    setNotice(null);
    return openRun.current;
  };

  const leave = (then: () => void) => {
    const go = () => { turn(); then(); };
    if (dirty || picking || drafting) setLeaving(() => go);
    else go();
  };

  /** Back to the list. A list of some time ago is read again. */
  const toList = () => {
    setOpen(null);
    if (Date.now() - loadedAt.current > STALE_MS) void load();
  };

  /** Sort the open writes of a survey by a fresh read, and keep the ones that can still land. */
  const settleOpen = (id: string, fresh: SurveyForm, just: Plan | null): Settled => {
    const ends = settle(sent.current.get(id) ?? [], fresh, just);
    if (ends.left.length) sent.current.set(id, ends.left);
    else sent.current.delete(id);
    return ends;
  };

  const openSurvey = async (row: { id: string; label: string }): Promise<SurveyForm | null> => {
    if (busy || working.current) return null;
    const at = turn();
    if (isSampleId(row.id)) {
      const form = sampleSet.find((f) => f.id === row.id) ?? null;
      if (form) setOpen(viewOf(form));
      return form;
    }
    setOpening(row.label);
    try {
      const fresh = await readSurvey(door, row.id);
      if (at !== openRun.current) return null;
      setOpening(null);
      patch(row.id, fresh);
      if (!fresh) {
        setNotice({ tone: "error", title: `${row.label} is not in the app any more`, text: "Another member took it out." });
        return null;
      }
      lost.current.delete(row.id);
      const early = earlyText(settleOpen(row.id, fresh.form, null));
      setOpen(viewOf(fresh.form));
      if (early) setNotice({ tone: "error", title: `Check ${nameOf(fresh.form)}`, text: early });
      return early ? null : fresh.form;
    } catch {
      if (at !== openRun.current) return null;
      setOpening(null);
      setNotice({ tone: "error", title: `${row.label} did not open`, text: "Its checklist and its history did not load. Check the connection, then try again." });
      return null;
    }
  };
  const openRow = (r: SurveyRow) => void openSurvey({ id: r.id, label: nameOf(r) });

  /** A new survey names the member who plans it, so with no email the app writes nothing. */
  const startNew = (edit: EditForm = newSurvey(today), copied = false) => {
    if (!loaded || busy) return;
    turn();
    if (!myEmail) {
      setNotice({ tone: "error", title: "You cannot plan a survey here", text: NO_VIEWER });
      return;
    }
    setOpen({ mode: "edit", edit, before: copied ? newSurvey(today) : edit, survey: null, copied });
  };

  const ask = async (text: string) => {
    const code = askedCode(rows, text);
    if (!code || busy || working.current || showSamples) return;
    const listed = rows.find((r) => r.code === code);
    if (listed) return openSurvey({ id: listed.id, label: code });
    const at = turn();
    setOpening(code);
    try {
      const row = (await door.read({ action: "object:survey.list", args: { filter: is("code", code), limit: 1, offset: 0 } }))[0];
      if (at !== openRun.current) return;
      setOpening(null);
      if (!row) setMissed(code);
      else void openSurvey({ id: String(row.id), label: code });
    } catch {
      if (at !== openRun.current) return;
      setOpening(null);
      setNotice({ tone: "error", title: `${code} could not be looked up`, text: "Check the connection, then press Enter again." });
    }
  };
  const onSearchKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === "Enter" && !e.nativeEvent.isComposing && e.target instanceof HTMLInputElement) void ask(e.target.value);
  };

  const author = (): Author => ({ name: me?.name || myEmail, email: myEmail, now: Date.now() });

  /** One change of the work. One that makes a save too large is refused. */
  const changeWork = (change: (work: Work) => Work): boolean => {
    if (!survey || busy || working.current) return false;
    const next = { ...held.current, work: change(held.current.work) };
    const room = hasRoom(survey, held.current, next, author(), uploading.current ? 1 : 0);
    setFull(!room);
    if (room) setBoxes(next);
    return room;
  };

  /** The file goes to the survey or to the form that was open at the click, and to no other one. */
  const pickFile = (item = "") => {
    if (!door.pickFile || picking || uploading.current || busy || !open || !myEmail) return;
    const photo = open.mode === "view";
    if (photo ? sample || !takes(open.form, "work") || held.current.work.photos.length >= MAX_NEW_PHOTOS : open.edit.files.length >= MAX_FILES) return;
    if (photo && !hasRoom(open.form, noBoxes(), held.current, author(), 1)) {
      setFull(true);
      return;
    }
    if (picks.current >= PICKS_PER_PAGE) {
      setPickError(`This page took ${PICKS_PER_PAGE} files, and it takes no more. Save your work, then reload the page to add more.`);
      return;
    }
    picks.current += 1;
    pickRun.current += 1;
    const at = pickRun.current;
    uploading.current = true;
    setPicking(true);
    setPickError(null);
    // No wait before the door call: the click of the member must reach the page at once, so the picker opens.
    let asked: Promise<PickedFile | null>;
    try {
      asked = door.pickFile({ object: photo ? "survey_photo" : "survey", field: photo ? "photo" : "files", accept: FILE_TYPES });
    } catch (e) {
      asked = Promise.reject(e);
    }
    asked.then(
      (file) => {
        if (at !== pickRun.current) return;
        uploading.current = false;
        setPicking(false);
        if (!file) return;
        const one = { key: newKey(), id: file.id, name: file.name };
        if (!photo) setOpen((o) => (o?.mode === "edit" ? { ...o, edit: { ...o.edit, files: [...o.edit.files, one] } } : o));
        else setBoxes((b) => ({ ...b, work: { ...b.work, photos: [...b.work.photos, { ...one, label: open.form.checks.find((c) => c.id === item)?.label ?? "", item, at: nextAt(b.work, Date.now()) }] } }));
      },
      (e: unknown) => {
        if (at !== pickRun.current) return;
        uploading.current = false;
        setPicking(false);
        setPickError(`The file did not upload, and nothing of it is kept. ${e instanceof Error && e.message ? e.message : "Try again."}`);
      },
    );
  };

  const readOlder = async () => {
    if (!survey?.id || sample || loadingOlder || busy) return;
    const { id, lineCount: count } = survey;
    const at = openRun.current;
    setLoadingOlder(true);
    try {
      const older = linesOf(await readLines(door, id, survey.lines.length));
      if (at !== openRun.current) return;
      setOpen((o) => {
        if (o?.mode !== "view" || o.form.id !== id || o.form.lineCount !== count) return o;
        const known = new Set(o.form.lines.map((l) => l.id));
        const added = older.filter((l) => !known.has(l.id));
        const lines = [...o.form.lines, ...added];
        return { ...o, form: { ...o.form, lines }, end: !added.length || lines.length > MAX_OFFSET };
      });
    } catch {
      if (at === openRun.current) setNotice({ tone: "error", title: "The older lines did not load", text: "Check the connection, then try again." });
    } finally {
      if (at === openRun.current) setLoadingOlder(false);
    }
  };

  // ── the writes ─────────────────────────────────────────────────────────────
  const stillOpen = (o: Open | null, id: string | null, at: number) => openRun.current === at || (!!id && o?.mode === "view" && o.form.id === id);

  /** Show a survey after the write `at`, or the list when it is gone, and never replace what the member opened since. `stay`: an editor keeps its boxes. True when a file that still uploads lost its form. */
  const showAfter = (next: SurveyForm | null, id: string | null, at: number, stay = false): boolean => {
    if (openRun.current === at) setLeaving(null);
    // The form is gone, so a file that still uploads for it has no place.
    const formGone = openRun.current === at && (!next || (open?.mode === "edit" ? !stay : !takes(next, "work")));
    const lostFile = formGone && uploading.current;
    if (formGone) dropPick();
    setOpen((o) => {
      if (!stillOpen(o, id, at)) return o;
      if (!next) return null;
      if (stay && o?.mode === "edit") return { ...o, edit: relocked(o.edit, next), survey: next };
      return stay && o?.mode === "view" && o.panel && takes(next, o.panel) ? { mode: "view", form: next, panel: o.panel } : viewOf(next);
    });
    return lostFile;
  };

  interface Write extends Omit<Checked, "before"> {
    /** The survey as the page read it, or null for a new one. */
    before: SurveyForm | null;
    done: Notice;
    /** True when the page read the survey in the same press, so the check before the send has nothing to add. */
    read?: boolean;
  }

  /** Read the survey again before a write, and after one with no clear answer. When it changed, write nothing, show it, and say what happened. True when it is as the page read it. */
  const checkFresh = async (w: Write, at: number, state: "before" | "unsure" | "refused"): Promise<boolean> => {
    const { before } = w;
    if (!before?.id) return true;
    const { id } = before;
    const name = nameOf(before);
    let read: Fresh | null = null;
    try {
      read = await readSurvey(door, id);
    } catch {
      setNotice(sent.current.has(id)
        ? { tone: "error", title: `The change to ${name} may be saved`, text: [READ_FAILED, w.draft ? "What you entered is still on this page." : ""].filter(Boolean).join(" ") }
        : { tone: "error", title: `${name} could not be checked`, text: "Nothing is saved, and what you entered is still here. Check the connection, then try again." });
      return false;
    }
    if (!changedSince(before, read?.form ?? null)) return true;
    patch(id, read);
    lost.current.delete(id);
    if (!read) {
      sent.current.delete(id);
      const typed = typedIn(w.boxes ?? noBoxes(), before).length ? "What you entered is not kept." : "";
      const lostFile = showAfter(null, id, at);
      setNotice(withLostFile({ tone: "error", title: `${name} is not in the app any more`, text: ["Another member took it out. Nothing is saved.", typed].filter(Boolean).join(" ") }, lostFile));
      return false;
    }
    const fresh = read.form;
    const ends = settleOpen(id, fresh, state === "unsure" ? w.plan : null);
    const end = staleNotice({ ...w, before }, state, ends, fresh);
    const lostFile = showAfter(fresh, id, at, !end.held && (!!w.draft || end.keep));
    if (openRun.current === at) {
      setTried(null);
      setFull(false);
      setBoxes((b) => settledBoxes(b, before, fresh, ends.clear));
    }
    setNotice(withLostFile(end.notice, lostFile));
    return false;
  };

  const write = async (w: Write) => {
    if (working.current) return;
    working.current = true;
    const at = openRun.current;
    const key = w.before?.id ?? `new-${at}`;
    setLeaving(null);
    setBusy(true);
    setNotice(null);
    try {
      if (!w.read && !(await checkFresh(w, at, "before"))) return;
      if (w.before) sent.current.set(key, [...(sent.current.get(key) ?? []), { plan: w.plan, draft: w.draft }]);
      const res = await run(w.plan, key);
      if (res.unsure) {
        if (await checkFresh(w, at, "unsure")) setNotice({ tone: "error", title: `${w.what} may not be saved`, text: res.message });
        return;
      }
      // The end of this write is known. An earlier one can still be open.
      sent.current.set(key, (sent.current.get(key) ?? []).filter((one) => one.plan !== w.plan));
      if (!sent.current.get(key)?.length) sent.current.delete(key);
      if (!res.ok) {
        // The store took the change of another member first. Show the survey as it is now.
        if (movedOn(res.message) && !(await checkFresh(w, at, "refused"))) return;
        if (/survey number already/i.test(res.message ?? "")) setOpen((o) => (openRun.current === at && o?.mode === "edit" ? { ...o, edit: { ...o.edit, code: newCode() } } : o));
        setNotice(notSaved(res.message, w.what));
        return;
      }
      // The write landed. When the read after it fails, the page closes the survey and says that it is saved, because what
      // it shows is out of date, and a second save of a new one would make it twice.
      const id = w.before?.id ?? createdId(res.data);
      const fresh = id ? await readSurvey(door, id).catch(() => null) : null;
      if (id && fresh) patch(id, fresh);
      else void load();
      const next = fresh?.form ?? null;
      const { draft } = w;
      const rest = draft && w.boxes ? clearBox(w.boxes, draft) : noBoxes();
      if (openRun.current === at) {
        setTried(null);
        setFull(false);
        if (draft && next) setBoxes((b) => fitBoxes(clearBox(b, draft), next));
      }
      const lostFile = showAfter(next, id, at, !!draft && (boxOf(draft.action) === "work" || draft.action === "solve"));
      if (res.edited) {
        setNotice(withLostFile({ tone: "error", title: `Check ${next ? nameOf(next) : ""}`.trim(), text: FIRST_SAVE_TEXT }, lostFile));
        return;
      }
      if (!next) {
        const typed = w.before && typedIn(rest, w.before).length ? "What you entered in the other forms is not kept." : "";
        setNotice(withLostFile({ ...w.done, text: ["It is saved, but the page could not read it again. Open it from the list to check it.", typed].filter(Boolean).join(" ") }, lostFile));
        return;
      }
      // An earlier write that landed late shows in this read. A change of the survey took its place, so there is no news then.
      const early = w.before ? earlyText(settleOpen(key, next, null)) : "";
      const gone = w.before ? goneText(rest, w.before, next) : "";
      setNotice(withLostFile(early && !draft ? { tone: "error", title: `Check ${nameOf(next)}`, text: `${w.done.title}. ${early}` }
        : { ...w.done, tone: gone ? "warning" : w.done.tone, text: [w.done.text, gone].filter(Boolean).join(" ") || undefined }, lostFile));
    } catch {
      if (openRun.current === at) setLeaving(null);
      setNotice({ tone: "error", title: `${w.what} may not be saved`, text: "The connection dropped. Open the survey from the list to check, then try again." });
    } finally {
      working.current = false;
      setResting(true);
      setBusy(false);
    }
  };

  const save = () => {
    if (open?.mode !== "edit" || busy || picking || uploading.current || left <= 0) return;
    const { edit, survey: before } = open;
    setTried("edit");
    const wrong = editProblems(edit, before);
    const count = Object.keys(wrong).length;
    const plan = savePlan(edit, author(), before);
    if (!myEmail || !plan || count) {
      setNotice({ tone: "error", title: "The survey is not saved yet", text: !myEmail ? NO_VIEWER : wrong.same ?? `Fix ${count === 1 ? "the field" : "the fields"} marked in red, then try again.` });
      return;
    }
    const name = nameOf(edit);
    void write({ before, plan, what: name, done: { tone: "success", title: `${name} ${before ? "is saved" : "is planned"}`, text: before ? undefined : "The app tells nobody, so tell the surveyor yourself." } });
  };

  /** One change of `form`. A sample changes on this page only. */
  const send = (form: SurveyForm, action: Action, item: string, typed: Boxes, read = false) => {
    if (busy || working.current || (boxOf(action) === "work" && uploading.current)) return;
    const draft: Draft = draftOf(typed, action, form, item);
    setTried({ action, item });
    const by = author();
    if (!myEmail) {
      setNotice({ tone: "error", title: "Nothing is saved", text: NO_VIEWER });
      return;
    }
    const wrong = draftProblems(form, draft);
    if (Object.keys(wrong).length) {
      // The problem can stand on another tab than the button.
      if (Object.keys(wrong).some((k) => k.startsWith("fix-")) || (wrong.typing && !typed.typing.item.trim())) setTab("measure");
      else if (wrong.typing || Object.keys(wrong).some((k) => k.startsWith("note-"))) setTab("checklist");
      return;
    }
    const plan = changePlan(form, draft, by);
    if (!plan) return;
    const done = changeDone(form, plan, draft, by);
    if (isSampleId(form.id)) {
      const next = afterPlan(form, plan);
      const rest = clearBox(typed, draft);
      setSamples(sampleSet.map((f) => (f.id === next.id ? next : f)));
      setOpen(viewOf(next));
      setTried(null);
      setFull(false);
      setBoxes(fitBoxes(rest, next));
      setResting(true);
      setNotice({ ...done, text: [done.text, goneText(rest, form, next), "Nothing is saved, because this is a sample."].filter(Boolean).join(" ") });
      return;
    }
    if (left <= 0) return;
    void write({ before: form, plan, draft, boxes: typed, done, read, what: `The change to ${nameOf(form)}` });
  };

  /** Open the survey, and start it at once when it is still as the row showed it. */
  const startNow = async (row: SurveyRow) => {
    const form = await openSurvey({ id: row.id, label: nameOf(row) });
    if (!form) return;
    if (form.status !== row.status || form.day !== row.day || form.surveyor !== row.surveyor) {
      setNotice({ tone: "error", title: `${nameOf(form)} changed. Check it, then try again.`, text: "Somebody else changed this survey. Nothing is saved." });
      return;
    }
    send(form, "start", "", noBoxes(), true);
  };

  // ── the header of the app: the page, or what is open and its actions ────────
  const actions = !open ? (
    <Button variant="primary" size="sm" icon="Plus" disabled={busy || !loaded} onClick={() => leave(() => startNew())}>New survey</Button>
  ) : open.mode === "edit" ? (
    <>
      <span role="status" className="hidden text-xs text-muted-foreground @[48rem]:inline">{slow ? "Approve the change in the card under the app" : picking ? "Waiting for the file" : dirty ? "Not saved yet" : ""}</span>
      <Button variant="primary" size="sm" icon="Check" loading={busy} disabled={busy || picking || left <= 0} onClick={save}>{open.survey ? "Save changes" : "Plan it"}</Button>
    </>
  ) : myEmail ? (
    <>
      <Button variant="ghost" size="sm" icon="Copy" disabled={busy || !loaded} onClick={() => leave(() => startNew(copyOf(open.form, today), true))}>Plan one like this</Button>
      {sample || !isLive(open.form) || open.form.status === "in review" ? null : <Button variant="secondary" size="sm" icon="Pencil" disabled={busy} onClick={() => leave(() => {
        const edit = editFormOf(open.form);
        setOpen({ mode: "edit", edit, before: edit, survey: open.form, copied: false });
      })}>Edit</Button>}
    </>
  ) : null;

  // ── the pieces of each page ────────────────────────────────────────────────
  // At none left a reload is right only after the last write ended: a reload also takes away its card.
  const budgetView = left === 1 || (left <= 0 && !busy) ? (
    <Alert icon="Info">
      <div className="min-w-0">
        <AlertTitle>{left <= 0 ? "This page can send no more changes" : "One more change fits on this page"}</AlertTitle>
        <AlertDescription>
          {left <= 0
            ? "Reload the page to make more changes. A reload drops each answer, photo and text that is not saved."
            : "So do all your work here first, then save it in one go. After that, reload the page to go on."}
        </AlertDescription>
      </div>
    </Alert>
  ) : null;

  const noticeView = notice ? (
    <InView on={notice}>
      <Alert variant={notice.tone === "error" ? "destructive" : "default"} icon={notice.tone === "success" ? "CircleCheck" : "TriangleAlert"}
        className={notice.tone === "warning" ? "border-warning bg-warning/10" : undefined}>
        <div className="flex min-w-0 flex-1 items-start justify-between gap-2">
          <div className="min-w-0">
            <AlertTitle className="break-words">{notice.title}</AlertTitle>
            {notice.text ? <AlertDescription className="break-words">{notice.text}</AlertDescription> : null}
          </div>
          <Button variant="ghost" size="icon-sm" icon="X" aria-label="Close the message" onClick={() => setNotice(null)} />
        </div>
      </Alert>
    </InView>
  ) : null;

  const editing = open?.mode === "edit";
  const unsaved = survey ? realWork(boxes.work, survey) : null;
  const leavingView = leaving ? (
    <InView on={leaving}>
      <Alert icon="TriangleAlert">
        <div className="flex min-w-0 flex-1 flex-col gap-2 @[48rem]:flex-row @[48rem]:items-center @[48rem]:justify-between">
          <div className="min-w-0">
            <AlertTitle>{editing ? "Leave without saving?" : unsaved && workCount(unsaved) ? `Leave without saving ${workText(unsaved)}?` : "Leave without saving what you entered?"}</AlertTitle>
            <AlertDescription>{editing ? "Your changes are not saved, and they are lost when you leave." : "What you entered here is not saved, and it is lost when you leave."}</AlertDescription>
          </div>
          <div className="flex shrink-0 flex-wrap gap-2">
            <Button variant="ghost" size="sm" onClick={() => setLeaving(null)}>{editing ? "Keep editing" : "Stay here"}</Button>
            <Button variant="destructive" size="sm" onClick={() => { const then = leaving; setLeaving(null); then?.(); }}>Leave and lose the changes</Button>
          </div>
        </div>
      </Alert>
    </InView>
  ) : null;

  const note = (title: string, text: string) => <Alert icon="Info"><div className="min-w-0"><AlertTitle>{title}</AlertTitle><AlertDescription>{text}</AlertDescription></div></Alert>;
  const retry = (title: string, text: string) => (
    <Alert variant="destructive" icon="TriangleAlert">
      <div className="flex min-w-0 flex-1 flex-wrap items-center justify-between gap-2">
        <div className="min-w-0"><AlertTitle>{title}</AlertTitle><AlertDescription>{text}</AlertDescription></div>
        <Button variant="secondary" size="sm" icon="RotateCw" onClick={() => void load()}>Try again</Button>
      </div>
    </Alert>
  );
  const head = (
    <>
      {/* New is off while a write runs, so the list says why. */}
      {busy && !door.sample ? (
        <p role="status" className="text-xs text-muted-foreground">{slow ? "Approve the change in the card under the app. New is off until then." : "Saving the change"}</p>
      ) : opening ? <p role="status" className="text-xs text-muted-foreground">{`Opening ${opening}`}</p> : null}
      {leavingView}
      {budgetView}
      {noticeView}
      {failed ? retry("The surveys did not load", `${failed} Check the connection, then try again.`) : noProblems ? retry("The open problems did not load", "The lists of surveys are right, and the problems are not in them. Check the connection, then try again.") : null}
      {capped.open ? note("Only 2,000 open surveys show", "The app holds more of them than one page reads. These are the ones with the earliest day, and My surveys, Needs action and the counts cover them only.") : null}
      {capped.problems && page === "lead" ? note("Not each open problem shows", "The app holds more than 500 of them. Mark the ones that are solved, and the others show.") : null}
      {showSamples ? (
        <Alert icon="Sparkles">
          <div className="flex min-w-0 flex-1 flex-col gap-2 @[48rem]:flex-row @[48rem]:items-center @[48rem]:justify-between">
            <div className="min-w-0">
              <AlertTitle>These are sample surveys</AlertTitle>
              <AlertDescription>Open one to answer its checklist or to review it. Nothing in a sample is saved. Your first survey takes their place.</AlertDescription>
            </div>
            <Button variant="ghost" size="sm" className="shrink-0" onClick={() => leave(() => { setSamplesHidden(true); setOpen(null); })}>Hide samples</Button>
          </div>
        </Alert>
      ) : null}
    </>
  );

  const loading = (
    <div className="flex flex-col gap-4" aria-busy="true" aria-label="Loading the surveys">
      <p role="status" className="text-xs text-muted-foreground">Reading the records. New is off until they load.</p>
      <Skeleton className="h-48" />
      <Skeleton className="h-16" />
      <Skeleton className="h-16" />
    </div>
  );

  const pageProps: PageProps = { rows, today, busy, onOpen: openRow };

  // ── All surveys ────────────────────────────────────────────────────────────
  /** The surveys as a list on a phone, and as a table on a wide page. */
  const listOf = (list: SurveyRow[]) => (
    <>
      <div className="flex flex-col gap-2 @[64rem]:hidden">
        <ul className="flex flex-col divide-y divide-border rounded-xl border border-border bg-card" aria-label="Surveys">
          {list.slice(0, phoneRows).map((r) => <li key={r.id}><SurveyButton {...pageProps} row={r} second={`${r.code} · ${nearDay(r.day, today)} · ${r.surveyorName || r.surveyor || "No surveyor"}`} /></li>)}
        </ul>
        {list.length > phoneRows ? (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs text-muted-foreground">{`The first ${phoneRows} of ${list.length} surveys show. Search to find the others.`}</p>
            <Button variant="secondary" size="sm" onClick={() => setPhoneRows((n) => n + PHONE_ROWS)}>Show more surveys</Button>
          </div>
        ) : null}
      </div>
      <div className="hidden @[64rem]:block">
        <DataTable
          pageSize={25}
          filterable={false}
          onRowClick={busy ? undefined : (row) => openRow(row as unknown as SurveyRow)}
          columns={[
            {
              key: "site", header: "Survey", minWidth: "13rem",
              cell: ({ row }: { row: SurveyRow }) => (
                <span className="flex min-w-0 flex-col gap-0.5">
                  {/* The site is the keyboard way into the row: the click of a table row reaches no key. */}
                  <button type="button" disabled={busy} onClick={(e) => { e.stopPropagation(); openRow(row); }}
                    className="rounded-sm text-left font-medium text-foreground hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60">
                    {row.site || "No site yet"}
                  </button>
                  <span className="text-xs text-muted-foreground">{[row.code, row.customer].filter(Boolean).join(" · ")}</span>
                </span>
              ),
            },
            {
              key: "day", header: "Day", cell: ({ row }: { row: SurveyRow }) => (
                <span className="flex min-w-0 flex-col gap-0.5"><span className="text-foreground">{nearDay(row.day, today)}</span><span className="text-xs font-medium text-destructive">{lateText(row, today)}</span></span>
              ),
            },
            { key: "surveyorName", header: "Surveyor", cell: ({ row }: { row: SurveyRow }) => <span className={row.surveyor ? "text-foreground" : "text-muted-foreground"}>{row.surveyorName || row.surveyor || "Nobody yet"}</span> },
            { key: "openItems", header: "Checklist", sortable: false, cell: ({ row }: { row: SurveyRow }) => <span className="text-muted-foreground">{progressText(row)}</span> },
            { key: "address", header: "Address", truncate: true, cell: ({ row }: { row: SurveyRow }) => <span className="text-muted-foreground">{oneLine(row.address)}</span> },
            { key: "status", header: "Status", sortable: false, cell: ({ row }: { row: SurveyRow }) => <RowBadges row={row} today={today} /> },
          ]}
          data={list as unknown as Row[]}
        />
      </div>
    </>
  );

  const chips: readonly { id: Show; label: string; count: number }[] = [
    { id: "open", label: "Open", count: summary.open }, { id: "late", label: "Late", count: summary.late }, { id: "review", label: "In review", count: summary.review }, { id: "problems", label: "With problems", count: summary.problems },
    { id: "accepted", label: "Accepted", count: summary.accepted }, { id: "cancelled", label: "Cancelled", count: summary.cancelled }, { id: "all", label: "All", count: summary.all },
  ];
  const samplesButton = !real.length && samplesHidden ? <Button variant="ghost" size="sm" onClick={() => setSamplesHidden(false)}>Show the samples</Button> : null;
  const firstSurvey = (
    <EmptyState icon="ClipboardCheck" title="No surveys yet"
      description="Plan a survey with its site, its day and a checklist. The surveyor answers it on the phone, and you review the work here."
      action={(
        <div className="flex flex-wrap justify-center gap-2">
          {samplesButton}
          <Button variant="primary" size="sm" icon="Plus" disabled={busy || !loaded} onClick={() => startNew()}>New survey</Button>
        </div>
      )} />
  );
  const surveysPage = (
    <>
      <div onKeyDown={onSearchKey}>
        <FilterBar
          search={q}
          onSearchChange={(text) => { setQ(text); setMissed(null); setPhoneRows(PHONE_ROWS); }}
          searchPlaceholder="Search the surveys"
          filters={chips.map((c) => ({ id: c.id, label: c.label, count: c.count, active: show === c.id }))}
          onFilterToggle={(id) => { setShow(id as Show); setPhoneRows(PHONE_ROWS); }}
          sort={{ options: [{ id: "day", label: "Day" }, { id: "site", label: "Site" }], value: sort, onChange: setSort }}
        />
      </div>
      {missed ? note(`No survey has the number ${missed}`, "Check it, then press Enter again.") : null}
      {capped.closed && (show === "accepted" || show === "cancelled" || show === "all" || !!q.trim()) ? (
        <p className="text-xs text-muted-foreground">This list does not hold each survey that is accepted or cancelled. It holds the newest 500, and older ones with an open problem. To open any other one, enter its whole number and press Enter.</p>
      ) : null}
      {shown.length ? listOf(shown) : missed ? null : (
        <EmptyState icon="SearchX" title="No survey matches here"
          description={q.trim() && matches.length ? `${plural(matches.length, "survey", "surveys")} outside this filter ${matches.length === 1 ? "matches." : "match."}` : "Change the search or the filter."}
          action={q.trim() && matches.length ? <Button variant="secondary" size="sm" onClick={() => setShow("all")}>Search in all surveys</Button>
            : <Button variant="secondary" size="sm" onClick={() => { setQ(""); setShow("all"); }}>Clear the search and the filter</Button>} />
      )}
    </>
  );

  const listPage = records === null ? loading : (
    <div className="flex flex-col gap-4">
      {head}
      {!rows.length ? (failed ? null : firstSurvey)
        : page === "mine" ? <MySurveysPage {...pageProps} email={myEmail} canWrite={left > 0} onStart={(r) => void startNow(r)} />
          : page === "lead" ? <NeedsActionPage {...pageProps} problems={problems} /> : surveysPage}
    </div>
  );

  const back = open?.mode === "edit" ? open.survey : null;
  const pickProps = { door, picking, pickError, onPick: pickFile, onSkipPick: dropPick };
  const detailPage = open ? (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Button variant="ghost" size="sm" icon="ArrowLeft" onClick={() => leave(() => (back ? setOpen(viewOf(back)) : toList()))}>{back ? "Back to the survey" : BACK[page]}</Button>
        <span className={editing ? "text-xs text-muted-foreground @[48rem]:hidden" : "text-xs text-muted-foreground"} role="status">{slow ? "Approve the change in the card under the app" : opening ? `Opening ${opening}` : ""}</span>
      </div>
      {leavingView}
      {budgetView}
      {noticeView}
      {open.mode === "edit" ? (
        <SurveyEditor {...pickProps} form={open.edit} saved={open.survey} copied={open.copied} choices={choices} today={today} problems={tried === "edit" ? editProblems(open.edit, open.survey) : {}} busy={busy}
          onChange={(change) => setOpen((o) => (o?.mode === "edit" ? { ...o, edit: change(o.edit) } : o))} />
      ) : (
        <SurveyView {...pickProps} key={open.form.id} form={open.form} sample={sample} today={today} email={myEmail} choices={sample ? surveyorChoices([], me) : choices}
          busy={busy} resting={resting} canWrite={sample || left > 0} block={myEmail ? null : NO_VIEWER} tab={tab} onTab={setTab} full={full}
          panel={open.panel} onPanel={(panel) => { setTried(null); setOpen((o) => (o?.mode === "view" ? { ...o, panel } : o)); }} boxes={boxes} onBoxes={setBoxes} onWork={changeWork}
          tried={tried === "edit" ? null : tried} onSend={(action, item = "") => send(open.form, action, item, held.current)}
          onOlder={open.end ? undefined : () => void readOlder()} loadingOlder={loadingOlder} />
      )}
    </div>
  ) : null;

  const openTitle = !open ? undefined : open.mode === "edit" ? (open.survey ? open.survey.code : "New survey") : [open.form.code, sample ? "(sample)" : ""].filter(Boolean).join(" ");
  const badge = (n: number) => (n ? String(n) : undefined);

  return (
    <AppShell
      title="Site survey"
      nav={[
        { id: "mine", label: "My surveys", icon: "ClipboardList", meta: badge(counts.mine) },
        { id: "lead", label: "Needs action", icon: "CalendarClock", meta: badge(counts.lead) },
        { id: "surveys", label: "All surveys", icon: "List" },
      ]}
      active={page}
      onNavigate={(id) => leave(() => { setPage(id as PageId); toList(); })}
      pageTitle={openTitle}
      actions={actions}
    >
      {() => (open ? detailPage : listPage)}
    </AppShell>
  );
}
