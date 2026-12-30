import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";

import {
  Alert, AlertDescription, AlertTitle, AppShell, Button, DataTable, EmptyState, FilterBar, Skeleton, useChangesLeft, useMe,
} from "@cc/ui/blocks";
import type { PickedFile, Row, StudioDataDoor } from "@cc/ui/blocks";

import {
  MAX_FILES, NO_VIEWER, afterPlan, allows, askedCode, boxOf, changeDone, changePlan, changedSince, clearBox, createdId, distinct, draftOf, draftProblems, earlyText, editFormOf, editProblems,
  engineerChoices, fitBoxes, followUpOf, followersOf, goneText, linesOf, movedOn, nameOf, newKey, newVisit, noBoxes, savePlan, searched, sentBefore, settle, settledBoxes,
  newsOf, ownText, staleNotice, startPanel, takes, todayOf, typedIn, viewerEmail, visitFormOf, visitRowOf, waitsForVisit, withLostFile,
  type Action, type Author, type BoxId, type Boxes, type Checked, type Draft, type EditForm, type Notice, type Plan, type Sent, type Settled, type VisitForm, type VisitRow,
} from "./data";
import { VisitEditor } from "./editor";
import { FIRST_SAVE_TEXT, READ_FAILED, sendOnce, type LostWrites } from "./lost";
import { MyDayPage, RowBadges, ToPlanPage, VisitButton, WeekPage, oneLine, waiting, type PageProps } from "./pages";
import { copyOfSample, isSampleId, sampleForms, sampleRows } from "./samples";
import { FILE_TYPES, VisitView } from "./view";
import { addDays, isLate, isoDay, isoTime, lateText, mondayOf, myDay, newCode, plural, slotText, startOfDay } from "./visiting";

/** The most pages of 100 rows that one read takes: the open visits, the closed ones, the reports with follow-up work, and one week. */
const OPEN_PAGES = 20;
const PAGES = 5;
/** The lines of the history that one read takes. The page shows the newest ones first, and reads older ones on a click. */
const LINES_READ = 100;
/** The pause between two pages of one long read. */
const PACE_MS = 80;
/** The largest offset of a read of the store. */
const MAX_OFFSET = 10_000;
/** The visits that the list of a phone shows at first, and the ones that one more click adds. */
const PHONE_ROWS = 100;
/** A list older than this is read again when the member comes back to it. */
const STALE_MS = 30_000;
/** The step button is off for this time after a change, so a second tap never takes a step that nobody read. */
const REST_MS = 900;

type Filter = { field: string; op: string; value: unknown }[];
const is = (field: string, value: string): Filter => [{ field, op: "eq", value }];

/**
 * The rows of one list, page by page: the door serves at most 100 rows a call. After a full read, one more read of one row
 * tells if the store holds more. It stops when `current` says that a newer read started, because the two together would
 * pass the call limit of the page. Null then.
 */
async function readPages(door: StudioDataDoor, filter: Filter, dir: "asc" | "desc", pages: number, current: () => boolean): Promise<{ rows: Row[]; more: boolean } | null> {
  const out: Row[] = [];
  const read = (limit: number, offset: number) => door.read({ action: "object:visit.list", args: { filter, sort: { field: "starts_at", dir }, limit, offset } });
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

/** How many visits of one status the store holds. The list shows the newest closed ones only, so it cannot count them. */
async function countOf(door: StudioDataDoor, status: "done" | "cancelled"): Promise<number> {
  const row = (await door.read({ action: "object:visit.aggregate", args: { filter: is("status", status), group_by: null, measures: [{ op: "count" }] } }))[0];
  const count = (row?.total as { count?: unknown } | undefined)?.count;
  if (typeof count !== "number") throw new Error("The visits that are over could not be counted.");
  return count;
}

/** The visits that follow the visits of `ids`. The store holds at most one for each. A long read keeps the pace of `readPages`. */
async function readFollowers(door: StudioDataDoor, ids: readonly string[]): Promise<Row[]> {
  const out: Row[] = [];
  for (let at = 0; at < ids.length; at += 100) {
    if (at) await new Promise((next) => setTimeout(next, PACE_MS));
    out.push(...await door.read({ action: "object:visit.list", args: { filter: [{ field: "follows", op: "in", value: ids.slice(at, at + 100) }], limit: 100, offset: 0 } }));
  }
  return out;
}

/** `readFollowers`, or null when it failed. The visits themselves are read then, so the page keeps them and says what is not sure. */
const followersOrNull = (door: StudioDataDoor, ids: readonly string[]): Promise<Row[] | null> => readFollowers(door, ids).catch(() => null);

/** The ids of the reports that ask for more work. Each one needs its follower, or the page shows a follow-up that is planned as open. */
const asking = (rows: readonly Row[]): string[] => distinct(rows).filter((r) => r.asks_follow_up === "yes").map((r) => String(r.id));

/** The visits of one week of the member, from Monday to Sunday. */
const weekFilter = (monday: string): Filter => [
  { field: "starts_at", op: "gte", value: isoTime(startOfDay(monday)) }, { field: "starts_at", op: "lt", value: isoTime(startOfDay(addDays(monday, 7))) },
];

/** One page of the history of a visit, the newest first. `visit` and `position` are hot, so a long history opens too. */
function readLines(door: StudioDataDoor, id: string, offset: number): Promise<Row[]> {
  return door.read({ action: "object:visit_line.list", args: { filter: is("visit", id), sort: { field: "position", dir: "desc" }, limit: LINES_READ, offset } });
}

/** A visit as the store holds it: the record for the list, the form of its page, and the visit that follows it. */
interface Fresh {
  record: Row;
  form: VisitForm;
  followers: Row[];
}

/** One visit by its id, with the newest lines of its history. Null when the store does not hold it. */
async function readVisit(door: StudioDataDoor, id: string): Promise<Fresh | null> {
  let record: Row | undefined;
  try {
    record = (await door.read({ action: "object:visit.get", args: { id } })).find((r) => String(r?.id) === id);
  } catch (e) {
    // The door says that a record is gone in words only. Any other failure is a failed read.
    if (e instanceof Error && /record is gone/i.test(e.message)) return null;
    throw e;
  }
  if (!record) return null;
  const form = visitFormOf(record, linesOf(await readLines(door, id, 0)));
  return { record, form, followers: form.status === "done" && form.followUp ? await readFollowers(door, [id]) : [] };
}

/** What is open: one visit on its page, or one in the editor. `visit` is the saved one of the editor, or null for a new one. */
type Open =
  | { mode: "view"; form: VisitForm; panel: BoxId | null; end?: boolean }
  | { mode: "edit"; edit: EditForm; before: EditForm; visit: VisitForm | null; from: VisitForm | null; copied: boolean };

const viewOf = (form: VisitForm): Open => ({ mode: "view", form, panel: startPanel(form) });
const openId = (o: Open | null): string | undefined => (!o ? undefined : o.mode === "view" ? o.form.id : o.visit?.id);

/** The words of a write that did not land, with the next step. */
function notSaved(message: string | undefined, what: string): Notice {
  const title = [what, "is not saved"].join(" ");
  if (/declined/i.test(message ?? "")) return { tone: "error", title, text: "You declined the change. Do it again when you are ready." };
  if (/visit number already/i.test(message ?? "")) return { tone: "error", title, text: "Its number was taken, so the page made a new one. Save it again." };
  if (/follow-up has a visit/i.test(message ?? "")) return { tone: "error", title, text: "Somebody planned this follow-up already. Go back to the first visit to open it." };
  return { tone: "error", title, text: [message ?? "The change did not go through.", "Try again."].join(" ") };
}

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/**
 * A result or a question, brought into the view of the member. It stands at the top of the page, and on a phone the button
 * of the press can be far below it. `nearest` moves nothing when it shows already. The page jumps and never glides, so it
 * is right for a member who asked for less motion. The focus stays where it is.
 */
function InView({ on, children }: { on: unknown; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    box.current?.scrollIntoView({ block: "nearest", behavior: "instant" });
  }, [on]);
  return <div ref={box} className="scroll-mt-4">{children}</div>;
}

type PageId = "day" | "week" | "plan" | "visits";
type Show = "open" | "late" | "missed" | "done" | "cancelled" | "all";
const BACK: Record<PageId, string> = { day: "My day", week: "Week", plan: "To plan", visits: "All visits" };

export default function Screen({ door }: { door: StudioDataDoor }) {
  const me = useMe();
  const myEmail = viewerEmail(me);
  const [now, setNow] = useState(() => Date.now());
  const today = isoDay(now);

  const [records, setRecords] = useState<Row[] | null>(null);
  // True when the page could not read which reports have their follow-up. The badge, and the list under To plan, can be wrong.
  const [badgesOld, setBadgesOld] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  // True after the first read that worked. Before it, the page does not know which visits the engineer has.
  const [loaded, setLoaded] = useState(false);
  // How many visits of each closed status the store holds. The list shows the newest ones only.
  const [closed, setClosed] = useState({ done: 0, cancelled: 0 });
  // True when the store holds more than one read takes.
  const [capped, setCapped] = useState({ open: false, closed: false, asks: false });
  const [weekCapped, setWeekCapped] = useState(false);
  const [monday, setMonday] = useState(() => mondayOf(isoDay(Date.now())));
  const [weekLoading, setWeekLoading] = useState(false);
  const [page, setPage] = useState<PageId>("day");
  const [open, setOpen] = useState<Open | null>(null);
  // The words of a visit that loads now, so a click shows at once that it worked.
  const [opening, setOpening] = useState<string | null>(null);
  // The form that the member tried to send, so its problems show.
  const [tried, setTried] = useState<"edit" | Action | null>(null);
  // The text of each form of the open visit. A change on one form loses no text of another one.
  const [boxes, setBoxes] = useState<Boxes>(noBoxes);
  const [busy, setBusy] = useState(false);
  const [resting, setResting] = useState(false);
  const [samplesHidden, setSamplesHidden] = useState(false);
  const [samples, setSamples] = useState<VisitForm[] | null>(null);
  const [leaving, setLeaving] = useState<null | (() => void)>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [loadingOlder, setLoadingOlder] = useState(false);
  // A photo that the page picks or uploads now. The save waits for it, so a report never goes without its photo.
  const [picking, setPicking] = useState(false);
  const [pickError, setPickError] = useState<string | null>(null);
  // The number of the last pick. A pick that the member skipped or left has an older number, and its file is dropped.
  const pickRun = useRef(0);
  /** True while a photo uploads. A write that ends later reads it here, because its own `picking` is of the click. */
  const uploading = useRef(false);
  // The number of the last open. A visit that loads after the member went on has an older number, and it does not open.
  const openRun = useRef(0);
  // The number and the time of the last read of the list, of the week and of the counts. A slow read never replaces a newer one.
  const loadRun = useRef(0);
  const weekRun = useRef(0);
  const countRun = useRef(0);
  const loadedAt = useRef(0);
  const loadingNow = useRef(false);
  const week = useRef(monday);
  // True until the first read chose the page: an engineer starts on My day, and a member with no visit on the week.
  const choosing = useRef(true);
  // True from the click of a write to its end. State changes at the next draw only, so a double click needs this.
  const working = useRef(false);
  // The page counts the changes, and the app only asks. `slow` is true while an approval card waits.
  const { left, card: slow } = useChangesLeft(door, busy);
  // The writes whose answer was lost. The next save of the same form looks for its own before it sends anything (`lost.ts`).
  const lost = useRef<LostWrites>(new Map());
  // The changes of each visit whose answer is not known. A change stays here until a read shows its end (`settle`).
  const sent = useRef<Map<string, Sent[]>>(new Map());
  const run = (plan: Plan, key: string) => sendOnce(door, lost.current, key, plan, ["code", "customer", "added_by_email"], (records ?? []).map((r) => String(r.id)));

  const [q, setQ] = useState("");
  // The number that a member asked for and that no visit has.
  const [missed, setMissed] = useState<string | null>(null);
  const [show, setShow] = useState<Show>("open");
  const [sort, setSort] = useState("time");
  const [phoneRows, setPhoneRows] = useState(PHONE_ROWS);

  // The clock of "late" and of "today": it moves each minute, so a page that stays open over midnight stays right.
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 60_000);
    return () => clearInterval(t);
  }, []);

  /** Count the closed visits again. A slow count never replaces a newer one. */
  const recount = useCallback(async (): Promise<void> => {
    countRun.current += 1;
    const at = countRun.current;
    const done = await countOf(door, "done");
    const cancelled = await countOf(door, "cancelled");
    if (at === countRun.current) setClosed({ done, cancelled });
  }, [door]);

  /** Read the visits of one week and put them in the list. The open ones are there already, and the closed ones can be old. */
  const loadWeek = useCallback(async (from: string): Promise<void> => {
    weekRun.current += 1;
    const at = weekRun.current;
    setWeekLoading(true);
    try {
      const read = await readPages(door, weekFilter(from), "asc", PAGES, () => at === weekRun.current);
      if (!read) return;
      const next = await followersOrNull(door, asking(read.rows));
      if (at !== weekRun.current) return;
      if (!next) setBadgesOld(true);
      setWeekCapped(read.more);
      setRecords((all) => distinct([...(all ?? []), ...(next ?? []), ...read.rows]));
    } catch {
      if (at === weekRun.current) setNotice({ tone: "error", title: "This week did not load whole", text: "A visit that is done or cancelled can be missing. Check the connection, then choose the week again." });
    } finally {
      if (at === weekRun.current) setWeekLoading(false);
    }
  }, [door]);

  const load = useCallback(async (): Promise<void> => {
    loadRun.current += 1;
    weekRun.current += 1;
    const at = loadRun.current;
    const current = () => at === loadRun.current;
    loadingNow.current = true;
    setWeekLoading(false);
    try {
      // The visit that starts first comes first, so a list that is cut keeps the late ones and today.
      const work = await readPages(door, is("work", "open"), "asc", OPEN_PAGES, current);
      const over = work && await readPages(door, is("work", "closed"), "desc", PAGES, current);
      const asks = over && await readPages(door, is("asks_follow_up", "yes"), "desc", PAGES, current);
      const from = week.current;
      const days = asks && await readPages(door, weekFilter(from), "asc", PAGES, current);
      if (!work || !over || !asks || !days) return;
      const followers = await followersOrNull(door, asking([...over.rows, ...asks.rows, ...days.rows]));
      if (!current()) return;
      await recount();
      if (!current()) return;
      loadingNow.current = false;
      loadedAt.current = Date.now();
      setCapped({ open: work.more, closed: over.more, asks: asks.more });
      setWeekCapped(days.more);
      // A visit that moved between two reads is in both. The later read is the right one.
      const all = distinct([...work.rows, ...over.rows, ...asks.rows, ...days.rows, ...(followers ?? [])]);
      setRecords(all);
      setBadgesOld(!followers);
      setLoaded(true);
      setFailed(null);
      if (choosing.current) {
        choosing.current = false;
        const mine = myDay(all.map(visitRowOf), myEmail, isoDay(Date.now()));
        if (all.length && !mine.todo.length && !mine.over.length && !mine.tomorrow.length) setPage("week");
      }
      // The member chose another week while this read ran.
      if (week.current !== from) void loadWeek(week.current);
    } catch (e) {
      if (!current()) return;
      loadingNow.current = false;
      setFailed(e instanceof Error && e.message ? e.message : "The visits did not load.");
      setRecords((r) => r ?? []);
    }
  }, [door, recount, loadWeek, myEmail]);
  useEffect(() => {
    void load();
  }, [load]);

  /** Put one fresh visit in the list, or take one that is gone out of it. A read that runs now can hold the old one, so it starts again. */
  const patch = (id: string, read: Fresh | null) => {
    setRecords((all) => {
      if (!all) return all;
      return read ? distinct([...all, ...read.followers, read.record]) : all.filter((r) => String(r.id) !== id);
    });
    if (loadingNow.current) void load();
    else recount().catch(() => setFailed("The number of closed visits did not load."));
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

  const real = useMemo(() => (records ?? []).map((r) => visitRowOf(r)), [records]);
  const showSamples = records !== null && !failed && real.length === 0 && !samplesHidden;
  const sampleSet = useMemo(() => samples ?? sampleForms(now, me), [samples, now, me]);
  const rows = useMemo(() => (showSamples ? sampleRows(sampleSet) : real), [showSamples, sampleSet, real]);
  const followers = useMemo(() => followersOf(rows), [rows]);
  const waits = useCallback((r: VisitRow) => waitsForVisit(r, followers.get(r.id)), [followers]);
  const choices = useMemo(() => engineerChoices(real, me), [real, me]);
  const counts = useMemo(() => waiting(rows, myEmail, today, now, waits), [rows, myEmail, today, now, waits]);
  const summary = useMemo(() => {
    const of = (status: string) => rows.filter((r) => r.status === status).length;
    const done = showSamples ? of("done") : closed.done;
    const cancelled = showSamples ? of("cancelled") : closed.cancelled;
    const opened = rows.filter((r) => r.status !== "done" && r.status !== "cancelled").length;
    return { open: opened, late: rows.filter((r) => isLate(r, now)).length, missed: of("missed"), done, cancelled, all: opened + done + cancelled };
  }, [rows, showSamples, closed, now]);

  const matches = useMemo(() => searched(rows, q), [rows, q]);
  const shown = useMemo(() => {
    const list = matches.filter((r) => (show === "all" || (show === "open" ? r.status !== "done" && r.status !== "cancelled" : show === "late" ? isLate(r, now) : r.status === show)));
    // The closed ones read the newest first, and the others read the next one first.
    const back = show === "done" || show === "cancelled" || show === "all" ? -1 : 1;
    return [...list].sort((a, b) => (sort === "customer" ? a.customer.localeCompare(b.customer) : 0) || back * a.startsAt.localeCompare(b.startsAt));
  }, [matches, show, sort, now]);

  // ── open and leave ─────────────────────────────────────────────────────────
  const visit = open?.mode === "view" ? open.form : null;
  const sample = isSampleId(openId(open));
  const dirty = open?.mode === "edit" && !same(open.edit, open.before);
  const drafting = !!visit && typedIn(boxes, visit).length > 0;

  // The plan form warns about another visit of the engineer, so its list must not be old. It is read again when the form opens.
  const planning = open?.mode === "edit" ? !open.visit : open?.panel === "plan" && !sample;
  const planOf = planning ? openId(open) ?? "new" : null;
  useEffect(() => {
    if (planOf && !loadingNow.current && Date.now() - loadedAt.current > STALE_MS) void load();
  }, [planOf, load]);
  const partial = !planning ? "" : failed ? "The page can miss another visit of this engineer at this time, because its list of visits can be old."
    : capped.open ? "The page can miss another visit of this engineer at this time, because the app holds more open visits than the page reads." : "";

  /** Stop the wait for a photo. Its file reaches no visit, also when the upload ends later. */
  const dropPick = () => {
    pickRun.current += 1;
    uploading.current = false;
    setPicking(false);
    setPickError(null);
  };

  /** Start on another visit or page. Each load and each pick of before is out of date now. */
  const turn = () => {
    openRun.current += 1;
    dropPick();
    setTried(null);
    setBoxes(noBoxes());
    setOpening(null);
    setLoadingOlder(false);
    setMissed(null);
    setNotice(null);
    return openRun.current;
  };

  /** Leave what is open. A change that is not saved, typed text, or a photo that still uploads asks first. */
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

  const toWeek = (next: string) => {
    week.current = next;
    setMonday(next);
    if (!showSamples) void loadWeek(next);
  };

  /** Sort the open writes of a visit by a fresh read (`settle` of `data.ts`), and keep the ones that can still land. */
  const settleOpen = (id: string, fresh: VisitForm, just: Plan | null): Settled => {
    const ends = settle(sent.current.get(id) ?? [], fresh, just);
    if (ends.left.length) sent.current.set(id, ends.left);
    else sent.current.delete(id);
    return ends;
  };

  /** Open one visit. Answers its form when it shows as the store holds it now, with no news about an earlier change. */
  const openVisit = async (row: { id: string; label: string }): Promise<VisitForm | null> => {
    if (busy || working.current) return null;
    const at = turn();
    if (isSampleId(row.id)) {
      const form = sampleSet.find((f) => f.id === row.id) ?? null;
      if (form) setOpen(viewOf(form));
      return form;
    }
    setOpening(row.label);
    try {
      const fresh = await readVisit(door, row.id);
      if (at !== openRun.current) return null;
      setOpening(null);
      patch(row.id, fresh);
      if (!fresh) {
        setNotice({ tone: "error", title: [row.label, "is not in the app any more"].join(" "), text: "Another member took it out." });
        return null;
      }
      lost.current.delete(row.id);
      const early = earlyText(settleOpen(row.id, fresh.form, null));
      setOpen(viewOf(fresh.form));
      if (early) setNotice({ tone: "error", title: ["Check", nameOf(fresh.form)].join(" "), text: early });
      return early ? null : fresh.form;
    } catch {
      if (at !== openRun.current) return null;
      setOpening(null);
      setNotice({ tone: "error", title: [row.label, "did not open"].join(" "), text: "Its status and its history did not load. Check the connection, then try again." });
      return null;
    }
  };
  const openRow = (r: VisitRow) => void openVisit({ id: r.id, label: nameOf(r) });

  /** Open the editor of a new visit. It names the member who plans it, so with no email the app writes nothing. */
  const startNew = (edit: EditForm = newVisit(Date.now()), more: { copied?: boolean; from?: VisitForm } = {}) => {
    if (!loaded || busy) return;
    turn();
    if (!myEmail) {
      setNotice({ tone: "error", title: "You cannot plan a visit here", text: NO_VIEWER });
      return;
    }
    setOpen({ mode: "edit", edit, before: edit, visit: null, from: more.from ?? null, copied: !!more.copied });
  };

  /** Enter in the search box: a whole visit number opens its visit, from the list or from the store. */
  const ask = async (text: string) => {
    const code = askedCode(rows, text);
    if (!code || busy || working.current || showSamples) return;
    const listed = rows.find((r) => r.code === code);
    if (listed) return openVisit({ id: listed.id, label: code });
    const at = turn();
    setOpening(code);
    try {
      const row = (await door.read({ action: "object:visit.list", args: { filter: is("code", code), limit: 1, offset: 0 } }))[0];
      if (at !== openRun.current) return;
      setOpening(null);
      if (!row) setMissed(code);
      else void openVisit({ id: String(row.id), label: code });
    } catch {
      if (at !== openRun.current) return;
      setOpening(null);
      setNotice({ tone: "error", title: [code, "could not be looked up"].join(" "), text: "Check the connection, then press Enter again." });
    }
  };
  const onSearchKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === "Enter" && !e.nativeEvent.isComposing && e.target instanceof HTMLInputElement) void ask(e.target.value);
  };

  /** Ask the page for one photo. It goes to the report that was open at the click, and to no other visit. */
  const pickFile = () => {
    if (!door.pickFile || picking || busy || !visit || sample || !takes(visit, "report")) return;
    if (draftOf(boxes, "draft", visit).photos.length >= MAX_FILES) return;
    pickRun.current += 1;
    const at = pickRun.current;
    uploading.current = true;
    setPicking(true);
    setPickError(null);
    // No wait before the door call: the click of the member must reach the page at once, so the picker opens.
    let asked: Promise<PickedFile | null>;
    try {
      asked = door.pickFile({ object: "visit", field: "photos", accept: FILE_TYPES });
    } catch (e) {
      asked = Promise.reject(e);
    }
    asked.then(
      (file) => {
        if (at !== pickRun.current) return;
        uploading.current = false;
        setPicking(false);
        if (file) setBoxes((b) => ({ ...b, report: { ...b.report, added: [...b.report.added, { key: newKey(), id: file.id, name: file.name }] } }));
      },
      (e: unknown) => {
        if (at !== pickRun.current) return;
        uploading.current = false;
        setPicking(false);
        setPickError(e instanceof Error && e.message ? e.message : "The photo did not upload. Try again.");
      },
    );
  };

  /** Read the next lines of a long history. A visit that changed or closed in the meantime keeps its own lines. */
  const readOlder = async () => {
    if (!visit?.id || sample || loadingOlder || busy) return;
    const { id, lineCount: count } = visit;
    const at = openRun.current;
    setLoadingOlder(true);
    try {
      const older = linesOf(await readLines(door, id, visit.lines.length));
      if (at !== openRun.current) return;
      setOpen((o) => {
        if (o?.mode !== "view" || o.form.id !== id || o.form.lineCount !== count) return o;
        const held = new Set(o.form.lines.map((l) => l.id));
        const added = older.filter((l) => !held.has(l.id));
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
  /** True when the page still shows what the write `at` started from, or the page of the same visit. */
  const stillOpen = (o: Open | null, id: string | null, at: number) => openRun.current === at || (!!id && o?.mode === "view" && o.form.id === id);

  /**
   * Show a visit after the write `at`, or the list when it is gone. The member can go away while the card waits, and the
   * end of the write must not replace what is open then. A leave question of before is out of date.
   *
   * Answers true when a photo that still uploads lost its form, so the notice must say it.
   *
   * `stay`: the write did not go. An open editor then keeps its boxes, and a page keeps its form while the visit takes it.
   */
  const showAfter = (next: VisitForm | null, id: string | null, at: number, stay = false): boolean => {
    if (openRun.current === at) setLeaving(null);
    // The report form is gone, so a photo that still uploads for it has no place.
    const formGone = openRun.current === at && (!next || !takes(next, "report"));
    const lostFile = formGone && uploading.current;
    if (formGone) dropPick();
    setOpen((o) => {
      if (!stillOpen(o, id, at)) return o;
      if (!next) return null;
      if (stay && o?.mode === "edit") return { ...o, visit: next };
      return stay && o?.mode === "view" && o.panel && takes(next, o.panel) ? { mode: "view", form: next, panel: o.panel } : viewOf(next);
    });
    return lostFile;
  };

  interface Write extends Omit<Checked, "before" | "me"> {
    /** The visit as the page read it, or null for a new one. */
    before: VisitForm | null;
    done: Notice;
    /** True when the page read the visit in the same press, so the check before the send has nothing to add. */
    read?: boolean;
  }

  /**
   * Read the visit again just before a write, and after a write with no clear answer. When it changed, write nothing: show
   * it as it is now, and say what happened. Answers true when it is as the page read it. A new one needs no check.
   *
   * `state` is `before` for the check of a click, `unsure` after a lost answer, and `refused` when the store took another
   * change first. The words of each one come from `staleNotice` of `data.ts`.
   */
  const checkFresh = async (w: Write, at: number, state: "before" | "unsure" | "refused"): Promise<boolean> => {
    const { before } = w;
    if (!before?.id) return true;
    const { id } = before;
    const name = nameOf(before);
    let read: Fresh | null = null;
    try {
      read = await readVisit(door, id);
    } catch {
      setNotice(sent.current.has(id)
        ? { tone: "error", title: ["The change to", name, "may be saved"].join(" "), text: READ_FAILED }
        : { tone: "error", title: [name, "could not be checked"].join(" "), text: "Nothing is saved. Check the connection, then try again." });
      return false;
    }
    if (!changedSince(before, read?.form ?? null)) return true;
    patch(id, read);
    lost.current.delete(id);
    if (!read) {
      sent.current.delete(id);
      const typed = typedIn(w.boxes ?? noBoxes(), before).length ? "What you typed is not kept." : "";
      const lostFile = showAfter(null, id, at);
      setNotice(withLostFile({ tone: "error", title: [name, "is not in the app any more"].join(" "), text: ["Another member took it out. Nothing is saved.", typed].filter(Boolean).join(" ") }, lostFile));
      return false;
    }
    const fresh = read.form;
    const again = sentBefore(sent.current.get(id) ?? [], w.plan);
    const ends = settleOpen(id, fresh, state === "unsure" ? w.plan : null);
    const end = staleNotice({ ...w, before, me: myEmail }, state, ends, fresh, again);
    const lostFile = showAfter(fresh, id, at, !end.held && (!!w.draft || end.keep));
    if (openRun.current === at) {
      setTried(null);
      setBoxes((b) => settledBoxes(b, before, fresh, ends.clear));
    }
    setNotice(withLostFile(end.notice, lostFile));
    return false;
  };

  /** The one way of each write: check the visit, send ONE write, read again, and say what happened. */
  const write = async (w: Write) => {
    if (working.current) return;
    working.current = true;
    const at = openRun.current;
    const key = w.before?.id ?? ["new", at].join("-");
    setLeaving(null);
    setBusy(true);
    setNotice(null);
    try {
      if (!w.read && !(await checkFresh(w, at, "before"))) return;
      if (w.before) sent.current.set(key, [...(sent.current.get(key) ?? []), { plan: w.plan, draft: w.draft }]);
      const res = await run(w.plan, key);
      if (res.unsure) {
        if (await checkFresh(w, at, "unsure")) setNotice({ tone: "error", title: [w.what, "may not be saved"].join(" "), text: res.message });
        return;
      }
      // The end of this write is known. An earlier one can still be open. A good edit takes the place of the ones before it.
      sent.current.set(key, (sent.current.get(key) ?? []).filter((one) => one.plan !== w.plan && !(res.ok && !w.draft && !one.draft)));
      if (!sent.current.get(key)?.length) sent.current.delete(key);
      if (!res.ok) {
        // The store took the change of another member first. Show the visit as it is now.
        if (movedOn(res.message) && !(await checkFresh(w, at, "refused"))) return;
        if (/visit number already/i.test(res.message ?? "")) setOpen((o) => (openRun.current === at && o?.mode === "edit" ? { ...o, edit: { ...o.edit, code: newCode() } } : o));
        // Two members planned one follow-up. The first visit then needs its follower, so its page has the link to it.
        const first = (w.plan.args.data as { follows?: { id?: unknown } | null }).follows?.id;
        if (/follow-up has a visit/i.test(res.message ?? "") && typeof first === "string") {
          const next = await readFollowers(door, [first]).catch(() => []);
          if (next.length) setRecords((all) => distinct([...(all ?? []), ...next]));
          else {
            setNotice({ ...notSaved(res.message, w.what), text: "Somebody planned this follow-up already, but the page could not read it. Open the first visit again from the list to find it." });
            return;
          }
        }
        setNotice(notSaved(res.message, w.what));
        return;
      }
      // The write landed. When the read after it fails, the page closes the visit and says that it is saved, because what
      // it shows is out of date, and a second save of a new one would make it twice.
      const id = w.before?.id ?? createdId(res.data);
      const fresh = id ? await readVisit(door, id).catch(() => null) : null;
      if (id && fresh) patch(id, fresh);
      else void load();
      const next = fresh?.form ?? null;
      const rest = w.draft && w.boxes ? clearBox(w.boxes, boxOf(w.draft.action)) : noBoxes();
      if (openRun.current === at) {
        setTried(null);
        const { draft } = w;
        if (draft && next) setBoxes((b) => fitBoxes(clearBox(b, boxOf(draft.action)), next));
      }
      const lostFile = showAfter(next, id, at);
      // `lost.ts` leaves each time out of its compare, and the start of a visit is a time that the member typed.
      const start = (w.plan.args.data as { starts_at?: unknown }).starts_at;
      if (res.edited || (!w.before && next && start !== next.startsAt)) {
        setNotice(withLostFile({ tone: "error", title: ["Check", next ? nameOf(next) : ""].join(" ").trim(), text: FIRST_SAVE_TEXT }, lostFile));
        return;
      }
      if (!next) {
        const typed = w.before && typedIn(rest, w.before).length ? "What you entered in the other forms is not kept." : "";
        setNotice(withLostFile({ ...w.done, text: ["It is saved, but the page could not read it again. Open it from the list to check it.", typed].filter(Boolean).join(" ") }, lostFile));
        return;
      }
      // An earlier write that landed late shows in this read. A change of the visit took its place, so there is no news then.
      const early = w.before ? earlyText(settleOpen(key, next, null)) : "";
      const gone = w.before ? goneText(rest, w.before, next) : "";
      setNotice(withLostFile(early && !w.draft ? { tone: "error", title: ["Check", nameOf(next)].join(" "), text: [[w.done.title, "."].join(""), early].join(" ") }
        : { ...w.done, tone: gone ? "warning" : w.done.tone, text: [w.done.text, gone].filter(Boolean).join(" ") || undefined }, lostFile));
    } catch {
      if (openRun.current === at) setLeaving(null);
      setNotice({ tone: "error", title: [w.what, "may not be saved"].join(" "), text: "The connection dropped. Open the visit from the list to check, then try again." });
    } finally {
      working.current = false;
      setResting(true);
      setBusy(false);
    }
  };

  const author = (): Author => ({ name: me?.name || myEmail, email: myEmail, now: Date.now() });

  const save = () => {
    if (open?.mode !== "edit" || busy || left <= 0) return;
    const { edit, visit: before } = open;
    setTried("edit");
    const count = Object.keys(editProblems(edit)).length;
    const plan = savePlan(edit, author(), before);
    if (!myEmail || !plan || count) {
      setNotice({ tone: "error", title: "The visit is not saved yet", text: !myEmail ? NO_VIEWER : ["Fix", count === 1 ? "the field" : "the fields", "marked in red, then try again."].join(" ") });
      return;
    }
    const name = nameOf(edit);
    void write({
      before, plan, what: name,
      done: { tone: "success", title: [name, before ? "is saved" : "is planned"].join(" "), text: before ? undefined : edit.follows ? "The report before it now shows its follow-up as planned." : "The app tells nobody, so tell the engineer yourself." },
    });
  };

  /** One change of `form`. A sample changes on this page only. `read`: the page read the visit in this press. */
  const send = (form: VisitForm, draft: Draft, typed: Boxes, read = false) => {
    if (busy || working.current || (boxOf(draft.action) === "report" && uploading.current)) return;
    setTried(draft.action);
    const by = author();
    if (!myEmail) {
      setNotice({ tone: "error", title: "Nothing is saved", text: NO_VIEWER });
      return;
    }
    if (Object.keys(draftProblems(form, draft)).length) return;
    const plan = changePlan(form, draft, by);
    if (!plan) return;
    const done = changeDone(form, plan, draft, todayOf(by.now));
    if (isSampleId(form.id)) {
      const next = afterPlan(form, plan);
      const rest = clearBox(typed, boxOf(draft.action));
      setSamples(sampleSet.map((f) => (f.id === next.id ? next : f)));
      setOpen(viewOf(next));
      setTried(null);
      setBoxes(fitBoxes(rest, next));
      setResting(true);
      setNotice({ ...done, text: [done.text, goneText(rest, form, next), "Nothing is saved, because this is a sample."].filter(Boolean).join(" ") });
      return;
    }
    if (left <= 0) return;
    void write({ before: form, plan, draft, boxes: typed, done, read, what: ["The change to", nameOf(form)].join(" ") });
  };
  const onSend = (draft: Draft) => {
    if (visit) send(visit, draft, boxes);
  };

  /** The step of My day: open the visit, and take the step at once when the visit is still as the row showed it. */
  const stepNow = async (row: VisitRow) => {
    const form = await openVisit({ id: row.id, label: nameOf(row) });
    if (!form) return;
    const action: Action = row.status === "planned" ? "go" : "arrive";
    if (form.status !== row.status || form.startsAt !== row.startsAt || form.engineer !== row.engineer || !allows(form, action)) {
      const own = ownText(newsOf(row.lineCount, form, myEmail), null, form);
      setNotice(own ? { tone: "error", title: ["Check", nameOf(form)].join(" "), text: [own, "This press saved nothing."].join(" ") }
        : { tone: "error", title: [nameOf(form), "changed. Check it, then try again."].join(" "), text: "Somebody else changed this visit. Nothing is saved." });
      return;
    }
    send(form, draftOf(noBoxes(), action, form), noBoxes(), true);
  };

  // ── the header of the app: the page, or what is open and its actions ────────
  const actions = !open ? (
    <Button variant="primary" size="sm" icon="Plus" disabled={busy || !loaded} onClick={() => leave(() => startNew())}>New visit</Button>
  ) : open.mode === "edit" ? (
    <>
      <span role="status" className="hidden text-xs text-muted-foreground @[48rem]:inline">{slow ? "Approve the change in the card under the app" : dirty ? "Not saved yet" : ""}</span>
      <Button variant="primary" size="sm" icon="Check" loading={busy} disabled={busy || left <= 0} onClick={save}>{open.visit ? "Save changes" : "Plan it"}</Button>
    </>
  ) : sample ? (
    <Button variant="secondary" size="sm" icon="Plus" disabled={busy || !loaded} onClick={() => leave(() => startNew(copyOfSample(open.form, Date.now()), { copied: true }))}>Plan one like this</Button>
  ) : myEmail ? (
    <Button variant="secondary" size="sm" icon="Pencil" disabled={busy} onClick={() => leave(() => {
      const edit = editFormOf(open.form);
      setOpen({ mode: "edit", edit, before: edit, visit: open.form, from: null, copied: false });
    })}>Edit</Button>
  ) : null;

  // ── the pieces of each page ────────────────────────────────────────────────
  // At none left a reload is right only after the last write ended: a reload also takes away its card.
  const budgetView = left === 1 || (left <= 0 && !busy) ? (
    <Alert icon="Info">
      <div className="min-w-0">
        <AlertTitle>{left <= 0 ? "This page can send no more changes" : "One more change fits on this page"}</AlertTitle>
        <AlertDescription>
          {left <= 0
            ? "Reload the page to make more changes. A reload drops any text and any photo that is not saved, so copy the text first."
            : "After the next one, reload the page to go on."}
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
  const leavingView = leaving ? (
    <InView on={leaving}>
      <Alert icon="TriangleAlert">
        <div className="flex min-w-0 flex-1 flex-col gap-2 @[48rem]:flex-row @[48rem]:items-center @[48rem]:justify-between">
          <div className="min-w-0">
            <AlertTitle>{editing ? "Leave without saving?" : "Leave without saving what you entered?"}</AlertTitle>
            <AlertDescription>{editing ? "Your changes are not saved, and they are lost when you leave." : "The words and the photos that you added are not saved, and they are lost when you leave."}</AlertDescription>
          </div>
          <div className="flex shrink-0 flex-wrap gap-2">
            <Button variant="ghost" size="sm" onClick={() => setLeaving(null)}>{editing ? "Keep editing" : "Keep writing"}</Button>
            <Button variant="destructive" size="sm" onClick={() => { const then = leaving; setLeaving(null); then?.(); }}>Leave and lose the changes</Button>
          </div>
        </div>
      </Alert>
    </InView>
  ) : null;

  const note = (title: string, text: string) => <Alert icon="Info"><div className="min-w-0"><AlertTitle>{title}</AlertTitle><AlertDescription>{text}</AlertDescription></div></Alert>;
  const head = (
    <>
      {/* New is off while a write runs, so the list says why. */}
      {busy && !door.sample ? (
        <p role="status" className="text-xs text-muted-foreground">{slow ? "Approve the change in the card under the app. New is off until then." : "Saving the change"}</p>
      ) : opening ? <p role="status" className="text-xs text-muted-foreground">{["Opening", opening].join(" ")}</p> : null}
      {leavingView}
      {budgetView}
      {noticeView}
      {failed ? (
        <Alert variant="destructive" icon="TriangleAlert">
          <div className="flex min-w-0 flex-1 flex-wrap items-center justify-between gap-2">
            <div className="min-w-0">
              <AlertTitle>The visits did not load</AlertTitle>
              <AlertDescription>{failed} Check the connection, then try again.</AlertDescription>
            </div>
            <Button variant="secondary" size="sm" icon="RotateCw" onClick={() => void load()}>Try again</Button>
          </div>
        </Alert>
      ) : null}
      {badgesOld && !failed ? (
        <Alert icon="Info">
          <div className="flex min-w-0 flex-1 flex-wrap items-center justify-between gap-2">
            <div className="min-w-0">
              <AlertTitle>A Follow-up badge can be wrong</AlertTitle>
              <AlertDescription>The page could not read which follow-ups are planned, so To plan can list one that is. The visits themselves are right.</AlertDescription>
            </div>
            <Button variant="secondary" size="sm" icon="RotateCw" onClick={() => void load()}>Try again</Button>
          </div>
        </Alert>
      ) : null}
      {capped.open ? note("Only 2,000 open visits show", "The app holds more of them than one page reads. These are the ones that start first, and My day, To plan, the counts and the warning about two visits at one time cover them only.") : null}
      {capped.asks && page === "plan" ? note("Only the newest 500 reports with follow-up work show", "An older report can still wait for its follow-up. Search for it in All visits by its number.") : null}
      {weekCapped && page === "week" ? note("Only the first 500 visits of this week show", "The week holds more visits than one page reads.") : null}
      {showSamples ? (
        <Alert icon="Sparkles">
          <div className="flex min-w-0 flex-1 flex-col gap-2 @[48rem]:flex-row @[48rem]:items-center @[48rem]:justify-between">
            <div className="min-w-0">
              <AlertTitle>These are sample visits</AlertTitle>
              <AlertDescription>Open one to take a step or to write its report. Nothing in a sample is saved. Your first visit takes their place.</AlertDescription>
            </div>
            <Button variant="ghost" size="sm" className="shrink-0" onClick={() => leave(() => { setSamplesHidden(true); setOpen(null); })}>Hide samples</Button>
          </div>
        </Alert>
      ) : null}
    </>
  );

  const loading = (
    <div className="flex flex-col gap-4" aria-busy="true" aria-label="Loading the visits">
      <p role="status" className="text-xs text-muted-foreground">Reading the records. New is off until they load.</p>
      <Skeleton className="h-48" />
      <Skeleton className="h-16" />
      <Skeleton className="h-16" />
    </div>
  );

  const pageProps: PageProps = { rows, today, now, busy, waits, onOpen: openRow };

  // ── All visits ─────────────────────────────────────────────────────────────
  /** The visits as a list on a phone, and as a table on a wide page. */
  const listOf = (list: VisitRow[]) => (
    <>
      <div className="flex flex-col gap-2 @[64rem]:hidden">
        <ul className="flex flex-col divide-y divide-border rounded-xl border border-border bg-card" aria-label="Visits">
          {list.slice(0, phoneRows).map((r) => <li key={r.id}><VisitButton {...pageProps} row={r} second={[r.code, slotText(r, today), r.engineerName || r.engineer || "No engineer"].join(" · ")} /></li>)}
        </ul>
        {list.length > phoneRows ? (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs text-muted-foreground">{["The first", phoneRows, "of", list.length, "visits show. Search to find the others."].join(" ")}</p>
            <Button variant="secondary" size="sm" onClick={() => setPhoneRows((n) => n + PHONE_ROWS)}>Show more visits</Button>
          </div>
        ) : null}
      </div>
      <div className="hidden @[64rem]:block">
        <DataTable
          pageSize={25}
          filterable={false}
          onRowClick={busy ? undefined : (row) => openRow(row as unknown as VisitRow)}
          columns={[
            {
              key: "customer", header: "Visit", minWidth: "13rem",
              cell: ({ row }: { row: VisitRow }) => (
                <span className="flex min-w-0 flex-col gap-0.5">
                  {/* The customer is the keyboard way into the row: the click of a table row reaches no key. */}
                  <button type="button" disabled={busy} onClick={(e) => { e.stopPropagation(); openRow(row); }}
                    className="rounded-sm text-left font-medium text-foreground hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60">
                    {row.customer || "No customer yet"}
                  </button>
                  <span className="text-xs text-muted-foreground">{row.code}</span>
                </span>
              ),
            },
            {
              key: "startsAt", header: "When", cell: ({ row }: { row: VisitRow }) => (
                <span className="flex min-w-0 flex-col gap-0.5">
                  <span className="text-foreground">{slotText(row, today)}</span>
                  <span className="text-xs font-medium text-destructive">{lateText(row, now)}</span>
                </span>
              ),
            },
            { key: "engineerName", header: "Engineer", cell: ({ row }: { row: VisitRow }) => <span className={row.engineer ? "text-foreground" : "text-muted-foreground"}>{row.engineerName || row.engineer || "Nobody yet"}</span> },
            { key: "address", header: "Site", truncate: true, cell: ({ row }: { row: VisitRow }) => <span className="text-muted-foreground">{oneLine(row.address)}</span> },
            { key: "status", header: "Status", sortable: false, cell: ({ row }: { row: VisitRow }) => <RowBadges row={row} now={now} waits={waits(row)} /> },
          ]}
          data={list as unknown as Row[]}
        />
      </div>
    </>
  );

  const chips: readonly { id: Show; label: string; count: number }[] = [
    { id: "open", label: "Open", count: summary.open }, { id: "late", label: "Late", count: summary.late }, { id: "missed", label: "Missed", count: summary.missed },
    { id: "done", label: "Done", count: summary.done }, { id: "cancelled", label: "Cancelled", count: summary.cancelled }, { id: "all", label: "All", count: summary.all },
  ];
  const samplesButton = !real.length && samplesHidden ? <Button variant="ghost" size="sm" onClick={() => setSamplesHidden(false)}>Show the samples</Button> : null;
  const firstVisit = (
    <EmptyState icon="CalendarDays" title="No visits yet"
      description="Plan each visit with its customer, its site and its time. The engineer runs it from the phone, and you see here what is late or needs a follow-up."
      action={(
        <div className="flex flex-wrap justify-center gap-2">
          {samplesButton}
          <Button variant="primary" size="sm" icon="Plus" disabled={busy || !loaded} onClick={() => startNew()}>New visit</Button>
        </div>
      )} />
  );
  const visitsPage = (
    <>
      <div onKeyDown={onSearchKey}>
        <FilterBar
          search={q}
          onSearchChange={(text) => { setQ(text); setMissed(null); setPhoneRows(PHONE_ROWS); }}
          searchPlaceholder="Search the visits"
          filters={chips.map((c) => ({ id: c.id, label: c.label, count: c.count, active: show === c.id }))}
          onFilterToggle={(id) => { setShow(id as Show); setPhoneRows(PHONE_ROWS); }}
          sort={{ options: [{ id: "time", label: "Time" }, { id: "customer", label: "Customer" }], value: sort, onChange: setSort }}
        />
      </div>
      {missed ? note(["No visit has the number", missed].join(" "), "Check it, then press Enter again.") : null}
      {capped.closed && (show === "done" || show === "cancelled" || show === "all" || !!q.trim()) ? (
        <p className="text-xs text-muted-foreground">This list does not hold each visit that is done or cancelled. It holds the newest 500, and older ones that another page read. To open any other one, enter its whole number and press Enter.</p>
      ) : null}
      {shown.length ? listOf(shown) : missed ? null : (
        <EmptyState icon="SearchX" title="No visit matches here"
          description={q.trim() && matches.length ? [plural(matches.length, "visit", "visits"), "outside this filter", matches.length === 1 ? "matches." : "match."].join(" ") : "Change the search or the filter."}
          action={q.trim() && matches.length ? <Button variant="secondary" size="sm" onClick={() => setShow("all")}>Search in all visits</Button>
            : <Button variant="secondary" size="sm" onClick={() => { setQ(""); setShow("all"); }}>Clear the search and the filter</Button>} />
      )}
    </>
  );

  const listPage = records === null ? loading : (
    <div className="flex flex-col gap-4">
      {head}
      {!rows.length ? (failed ? null : firstVisit)
        : page === "day" ? <MyDayPage {...pageProps} email={myEmail} canWrite={left > 0} onStep={(r) => void stepNow(r)} />
          : page === "week" ? <WeekPage {...pageProps} monday={monday} loading={weekLoading} onWeek={toWeek} canNew={!busy && loaded} onNew={(day) => startNew(newVisit(Date.now(), day === today ? {} : { when: [day, "09:00"].join("T") }))} />
            : page === "plan" ? <ToPlanPage {...pageProps} /> : visitsPage}
    </div>
  );

  const back = open?.mode === "edit" ? open.visit ?? open.from : null;
  const detailPage = open ? (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Button variant="ghost" size="sm" icon="ArrowLeft" onClick={() => leave(() => (back ? setOpen(viewOf(back)) : toList()))}>{back ? "Back to the visit" : BACK[page]}</Button>
        <span className={editing ? "text-xs text-muted-foreground @[48rem]:hidden" : "text-xs text-muted-foreground"} role="status">{slow ? "Approve the change in the card under the app" : opening ? ["Opening", opening].join(" ") : ""}</span>
      </div>
      {leavingView}
      {budgetView}
      {noticeView}
      {open.mode === "edit" ? (
        <VisitEditor partial={partial} form={open.edit} copied={open.copied} rows={real} choices={choices} today={today} now={now} problems={tried === "edit" ? editProblems(open.edit) : {}} busy={busy}
          onChange={(change) => setOpen((o) => (o?.mode === "edit" ? { ...o, edit: change(o.edit) } : o))} />
      ) : (
        <VisitView partial={partial} key={open.form.id} form={open.form} sample={sample} today={today} now={now} rows={rows} choices={sample ? engineerChoices([], me) : choices} next={open.form.id ? followers.get(open.form.id) : undefined}
          door={door} busy={busy} resting={resting} canWrite={sample || left > 0} block={myEmail ? null : NO_VIEWER}
          panel={open.panel} onPanel={(panel) => { setTried(null); setOpen((o) => (o?.mode === "view" ? { ...o, panel } : o)); }} boxes={boxes} onBoxes={setBoxes}
          tried={tried === "edit" ? null : tried} onSend={onSend} onFollowUp={() => leave(() => startNew(followUpOf(open.form, Date.now()), { from: open.form }))}
          onOpen={(id, label) => leave(() => void openVisit({ id, label }))} picking={picking} pickError={pickError} onPick={pickFile} onSkipPick={dropPick}
          onOlder={open.end ? undefined : () => void readOlder()} loadingOlder={loadingOlder} />
      )}
    </div>
  ) : null;

  const openTitle = !open ? undefined : open.mode === "edit" ? (open.visit ? open.visit.code : "New visit") : [open.form.code, sample ? "(sample)" : ""].filter(Boolean).join(" ");
  const badge = (n: number) => (n ? String(n) : undefined);

  return (
    <AppShell
      title="Field visits"
      nav={[
        { id: "day", label: "My day", icon: "Sun", meta: badge(counts.mine) },
        { id: "week", label: "Week", icon: "CalendarDays" },
        { id: "plan", label: "To plan", icon: "CalendarClock", meta: badge(counts.plan) },
        { id: "visits", label: "All visits", icon: "List" },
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
