import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";

import {
  Alert, AlertDescription, AlertTitle, AppShell, Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, DataTable, EmptyState, FilterBar, Icon,
  Skeleton, StatTile, useChangesLeft, useMe,
} from "@cc/ui/blocks";
import type { PickedFile, Row, StudioDataDoor } from "@cc/ui/blocks";

import {
  MAX_FILES, NO_VIEWER, afterPlan, allows, changeDone, changePlan, changedSince, clearBox, createdId, distinct, draftProblems, earlyText, editFormOf, editProblems, fitBoxes,
  goneText, isDone, linesOf, movedOn, newKey, newShipment, noBoxes, rowOf, savePlan, scanned, sentBefore, settle, settledBoxes, shipFormOf, shipRowOf, staleNotice,
  startTab, takenText, typedIn, withLostFile, viewerEmail, withReference,
  type Action, type Author, type Boxes, type Checked, type Draft, type EditForm, type Notice, type Plan, type Sent, type Settled, type ShipForm, type ShipRow,
} from "./data";
import { FIRST_SAVE_TEXT, READ_FAILED, sendOnce, type LostWrites } from "./lost";
import { FILE_TYPES, ShipEditor, type Pick, type PickField } from "./editor";
import {
  codeOf, dueText, hasProblem, isDelivered, isDueToday, isLate, isoDay, nextStep, numberText, plural, summaryOf, todayLists, urgency, whenText,
} from "./shipping";
import { copyOfSample, isSampleId, sampleForms, sampleRows } from "./samples";
import { ShipView, badgesOf } from "./view";

/** The most pages of 100 rows that one read takes: the shipments with work left, and the finished ones. */
const OPEN_PAGES = 20;
const DONE_PAGES = 5;
/** The lines of the history that one read takes. The page shows the newest ones first, and reads older ones on a click. */
const LINES_READ = 100;
/** The pause between two pages of one long read. */
const PACE_MS = 80;
/** The largest offset of a read of the store. */
const MAX_OFFSET = 10_000;
/** The shipments that the list of a phone shows at first, and the ones that one more click adds. */
const PHONE_ROWS = 100;
/** A list older than this is read again when the member comes back to it. */
const STALE_MS = 30_000;

/** The shipments with work left, and the finished ones. The store computes `work`, and it is hot. */
const workIs = (work: "open" | "done") => [{ field: "work", op: "eq", value: work }];

/**
 * The rows of one list, page by page: the door serves at most 100 rows a call. After a full read, one more read of one row
 * tells if the store holds more. It stops when `current` says that a newer read started, because the two together would
 * pass the call limit of the page. Null then.
 */
async function readPages(door: StudioDataDoor, args: Record<string, unknown>, pages: number, current: () => boolean): Promise<{ rows: Row[]; more: boolean } | null> {
  const out: Row[] = [];
  const read = (limit: number, offset: number) => door.read({ action: "object:shipment.list", args: { ...args, limit, offset } });
  for (let page = 0; page < pages; page += 1) {
    const rows = await read(100, page * 100);
    if (!current()) return null;
    out.push(...rows);
    if (rows.length < 100) return { rows: distinct(out), more: false };
    // The page refuses a screen that makes more than 20 calls in a second, so a long list reads at an even pace.
    await new Promise((next) => setTimeout(next, PACE_MS));
    if (!current()) return null;
  }
  return { rows: distinct(out), more: (await read(1, pages * 100)).length > 0 };
}

/** How many finished shipments the store holds. The list shows the newest ones only, so it cannot count them. */
async function countDone(door: StudioDataDoor): Promise<number> {
  const row = (await door.read({ action: "object:shipment.aggregate", args: { filter: workIs("done"), group_by: null, measures: [{ op: "count" }] } }))[0];
  const count = (row?.total as { count?: unknown } | undefined)?.count;
  if (typeof count !== "number") throw new Error("The finished shipments could not be counted.");
  return count;
}

/** One page of the history of a shipment, the newest first. `shipment` and `position` are hot, so a long history opens too. */
function readLines(door: StudioDataDoor, id: string, offset: number): Promise<Row[]> {
  return door.read({
    action: "object:shipment_event.list",
    args: { filter: [{ field: "shipment", op: "eq", value: id }], sort: { field: "position", dir: "desc" }, limit: LINES_READ, offset },
  });
}

/** A shipment as the store holds it: the record for the list, and the form of its page. */
interface Fresh {
  record: Row;
  form: ShipForm;
}

/** One shipment by its id, with the newest lines of its history. Null when the store does not hold it. */
async function readShipment(door: StudioDataDoor, id: string): Promise<Fresh | null> {
  let record: Row | undefined;
  try {
    record = (await door.read({ action: "object:shipment.get", args: { id } })).find((r) => String(r?.id) === id);
  } catch (e) {
    // The door says that a record is gone in words only. Any other failure is a failed read.
    if (e instanceof Error && /record is gone/i.test(e.message)) return null;
    throw e;
  }
  return record ? { record, form: shipFormOf(record, linesOf(await readLines(door, id, 0))) } : null;
}

/** The shipments of the store with one reference or one tracking number. A record of another door can hold small letters. */
function readByCode(door: StudioDataDoor, field: "reference" | "tracking", typed: string): Promise<Row[]> {
  const values = [...new Set([codeOf(typed), typed.trim()])];
  return door.read({ action: "object:shipment.list", args: { filter: [{ field, op: "in", value: values }], limit: 100, offset: 0 } });
}

/** What is open: one shipment on its page, or one in the editor. `ship` is the saved one of the editor, or null for a new one. */
type Open =
  | { mode: "view"; form: ShipForm; tab: Action | null; end?: boolean }
  | { mode: "edit"; edit: EditForm; before: EditForm; ship: ShipForm | null; copied: boolean };

const viewOf = (form: ShipForm): Open => ({ mode: "view", form, tab: startTab(form, isoDay(Date.now())) });
const openId = (o: Open | null): string | undefined => (!o ? undefined : o.mode === "view" ? o.form.id : o.ship?.id);

/** The words of a write that did not land, with the next step. */
function notSaved(message: string | undefined, what: string): Notice {
  const title = [what, "is not saved"].join(" ");
  if (/declined/i.test(message ?? "")) return { tone: "error", title, text: "You declined the change. Do it again when you are ready." };
  if (/this reference already/i.test(message ?? "")) return { tone: "error", title, text: takenText("") };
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

type PageId = "shipments" | "today";
type Show = "moving" | "late" | "problem" | "today" | "delivered" | "all";

export default function Screen({ door }: { door: StudioDataDoor }) {
  const me = useMe();
  const myEmail = viewerEmail(me);
  const [now, setNow] = useState(() => Date.now());
  const today = isoDay(now);

  const [records, setRecords] = useState<Row[] | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  // True after the first read that worked. Before it, the page does not know which references are taken.
  const [loaded, setLoaded] = useState(false);
  // How many finished shipments the store holds. The list shows the newest ones only.
  const [doneCount, setDoneCount] = useState(0);
  // True when the store holds more than one read takes.
  const [capped, setCapped] = useState({ open: false, done: false });
  const [page, setPage] = useState<PageId>("shipments");
  const [open, setOpen] = useState<Open | null>(null);
  // The words of a shipment that loads now, so a click or a scan shows at once that it worked.
  const [opening, setOpening] = useState<string | null>(null);
  // The form that the member tried to send, so its problems show.
  const [tried, setTried] = useState<"edit" | Action | null>(null);
  // The text of each form of the open shipment. A change on one tab loses no text of another one.
  const [boxes, setBoxes] = useState<Boxes>(noBoxes);
  const [busy, setBusy] = useState(false);
  const [samplesHidden, setSamplesHidden] = useState(false);
  const [samples, setSamples] = useState<ShipForm[] | null>(null);
  const [leaving, setLeaving] = useState<null | (() => void)>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [loadingOlder, setLoadingOlder] = useState(false);
  // A file that the page picks or uploads now. The save waits for it, so a shipment never goes without its file.
  const [picking, setPicking] = useState<PickField | null>(null);
  const [pickError, setPickError] = useState<Pick["pickError"]>(null);
  // The number of the last pick. A pick that the member skipped or left has an older number, and its file is dropped.
  const pickRun = useRef(0);
  /** True while a file uploads. A write that ends later reads it here, because its own `picking` is of the click. */
  const uploading = useRef(false);
  // The number of the last open. A shipment that loads after the member went on has an older number, and it does not open.
  const openRun = useRef(0);
  // The number and the time of the last read of the list. A slow read never replaces a newer one.
  const loadRun = useRef(0);
  const countRun = useRef(0);
  const loadedAt = useRef(0);
  const loadingNow = useRef(false);
  // True from the click of a write to its end. State changes at the next draw only, so a double click needs this.
  const working = useRef(false);
  const listBox = useRef<HTMLDivElement>(null);
  // The page counts the changes, and the app only asks. `slow` is true while an approval card waits.
  const { left, card: slow } = useChangesLeft(door, busy);
  // The writes whose answer was lost. The next save of the same form looks for its own before it sends anything (`lost.ts`).
  const lost = useRef<LostWrites>(new Map());
  // The changes of each shipment whose answer is not known. A change stays here until a read shows its end (`settle`).
  const sent = useRef<Map<string, Sent[]>>(new Map());
  const run = (plan: Plan, key: string) => sendOnce(door, lost.current, key, plan, ["reference", "customer", "added_by_email"], (records ?? []).map((r) => String(r.id)));

  const [q, setQ] = useState("");
  // The text of a scan that no shipment has. The list offers to book it.
  const [missed, setMissed] = useState<string | null>(null);
  const [show, setShow] = useState<Show>("moving");
  const [sort, setSort] = useState("action");
  const [phoneRows, setPhoneRows] = useState(PHONE_ROWS);

  // The clock of "late": it moves each minute, so a page that stays open over midnight stays right.
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 60_000);
    return () => clearInterval(t);
  }, []);

  /** Count the finished shipments again. A slow count never replaces a newer one. */
  const recount = useCallback(async (): Promise<void> => {
    countRun.current += 1;
    const at = countRun.current;
    const count = await countDone(door);
    if (at === countRun.current) setDoneCount(count);
  }, [door]);

  const load = useCallback(async (): Promise<void> => {
    loadRun.current += 1;
    const at = loadRun.current;
    const current = () => at === loadRun.current;
    loadingNow.current = true;
    try {
      // The shipment that is due first comes first, so a list that is cut keeps the late ones.
      const work = await readPages(door, { filter: workIs("open"), sort: { field: "due", dir: "asc" } }, OPEN_PAGES, current);
      const done = work && await readPages(door, { filter: workIs("done"), sort: { field: "delivered_at", dir: "desc" } }, DONE_PAGES, current);
      if (!done || !current()) return;
      await recount();
      if (!current()) return;
      loadingNow.current = false;
      loadedAt.current = Date.now();
      setCapped({ open: work.more, done: done.more });
      // A shipment that was delivered between the two reads is in both. The later read is the right one.
      setRecords(distinct([...work.rows, ...done.rows]));
      setLoaded(true);
      setFailed(null);
    } catch (e) {
      if (!current()) return;
      loadingNow.current = false;
      setFailed(e instanceof Error && e.message ? e.message : "The shipments did not load.");
      setRecords((r) => r ?? []);
    }
  }, [door, recount]);
  useEffect(() => {
    void load();
  }, [load]);

  /** Put one fresh shipment in the list, or take one that is gone out of it. A read that runs now can hold the old one, so it starts again. */
  const patch = (id: string, record: Row | null) => {
    setRecords((all) => {
      if (!all) return all;
      if (!record) return all.filter((r) => String(r.id) !== id);
      return all.some((r) => String(r.id) === id) ? all.map((r) => (String(r.id) === id ? record : r)) : [...all, record];
    });
    if (loadingNow.current) void load();
    else recount().catch(() => setFailed("The number of delivered shipments did not load."));
  };

  // A success notice closes after 6 s. An error stays until the next action.
  useEffect(() => {
    if (notice?.tone !== "success") return;
    const t = setTimeout(() => setNotice(null), 6000);
    return () => clearTimeout(t);
  }, [notice]);

  const real = useMemo(() => (records ?? []).map((r) => shipRowOf(r)), [records]);
  const showSamples = records !== null && !failed && real.length === 0 && !samplesHidden;
  const sampleSet = useMemo(() => samples ?? sampleForms(now, me), [samples, now, me]);
  const rows = useMemo(() => (showSamples ? sampleRows(sampleSet) : real), [showSamples, sampleSet, real]);
  // The finished ones come from the count of the store, because the list holds only the newest of them.
  const summary = useMemo(() => {
    const work = summaryOf(rows.filter((r) => !isDone(r)), today);
    const done = showSamples ? rows.filter(isDone).length : doneCount;
    return { ...work, delivered: work.delivered + done, all: work.moving + work.delivered + done };
  }, [rows, showSamples, doneCount, today]);
  const lists = useMemo(() => todayLists(rows, today), [rows, today]);

  const matches = useMemo(() => {
    const text = q.trim().toLowerCase();
    return !text ? rows : rows.filter((r) => [r.reference, r.customer, r.carrier, r.tracking].join("\n").toLowerCase().includes(text));
  }, [rows, q]);
  const shown = useMemo(() => {
    const list = matches.filter((r) => (show === "all" || (show === "moving" ? !isDelivered(r) : show === "late" ? isLate(r, today)
      : show === "problem" ? hasProblem(r) : show === "today" ? isDueToday(r, today) : isDelivered(r))));
    return [...list].sort((a, b) => {
      if (sort === "reference") return a.reference.localeCompare(b.reference);
      const first = sort === "action" ? urgency(a, today) - urgency(b, today) : 0;
      // The delivered ones read the newest first, and the others read the due day first.
      return first || (isDelivered(a) && isDelivered(b) ? b.deliveredAt.localeCompare(a.deliveredAt) : (a.due || "9999").localeCompare(b.due || "9999"))
        || a.reference.localeCompare(b.reference);
    });
  }, [matches, show, sort, today]);

  // ── open and leave ─────────────────────────────────────────────────────────
  const ship = open?.mode === "view" ? open.form : null;
  const sample = isSampleId(openId(open));
  const dirty = open?.mode === "edit" && !same(open.edit, open.before);
  const drafting = !!ship && typedIn(boxes, ship.stage).length > 0;

  /** Stop the wait for a file. Its file reaches no shipment, also when the upload ends later. */
  const dropPick = () => {
    pickRun.current += 1;
    uploading.current = false;
    setPicking(null);
    setPickError(null);
  };

  /** Start on another shipment or page. Each load and each pick of before is out of date now. */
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

  /** Leave what is open. A change that is not saved, typed text, or a file that still uploads asks first. */
  const leave = (then: () => void) => {
    const go = () => { turn(); then(); };
    if (dirty || picking || drafting) setLeaving(() => go);
    else go();
  };

  /** Back to the list. A list of some time ago is read again. With a mouse, the search box is ready for the next scan. */
  const toList = () => {
    setOpen(null);
    if (Date.now() - loadedAt.current > STALE_MS) void load();
    if (window.matchMedia?.("(pointer: fine)").matches) setTimeout(() => listBox.current?.querySelector("input")?.focus(), 0);
  };

  /** Sort the open writes of a shipment by a fresh read (`settle` of `data.ts`), and keep the ones that can still land. */
  const settleOpen = (id: string, fresh: ShipForm, just: Plan | null): Settled => {
    const ends = settle(sent.current.get(id) ?? [], fresh, just);
    if (ends.left.length) sent.current.set(id, ends.left);
    else sent.current.delete(id);
    return ends;
  };

  const openShip = async (row: { id: string; reference: string }) => {
    if (busy || working.current) return;
    const at = turn();
    if (isSampleId(row.id)) {
      const form = sampleSet.find((f) => f.id === row.id);
      if (form) setOpen(viewOf(form));
      return;
    }
    setOpening(row.reference);
    try {
      const fresh = await readShipment(door, row.id);
      if (at !== openRun.current) return;
      setOpening(null);
      patch(row.id, fresh?.record ?? null);
      if (!fresh) {
        setNotice({ tone: "error", title: [row.reference, "is not in the app any more"].join(" "), text: "Another member took it out." });
        return;
      }
      lost.current.delete(row.id);
      const early = earlyText(settleOpen(row.id, fresh.form, null));
      setOpen(viewOf(fresh.form));
      if (early) setNotice({ tone: "error", title: ["Check", row.reference].join(" "), text: early });
    } catch {
      if (at !== openRun.current) return;
      setOpening(null);
      setNotice({ tone: "error", title: [row.reference, "did not open"].join(" "), text: "Its stage and its history did not load. Check the connection, then try again." });
    }
  };

  /** Open the editor of a new shipment. It names the member who books it, so with no email the app writes nothing. */
  const startNew = (edit: EditForm = newShipment(), copied = false) => {
    if (!loaded || busy) return;
    turn();
    if (!myEmail) {
      setNotice({ tone: "error", title: "You cannot book a shipment here", text: NO_VIEWER });
      return;
    }
    setOpen({ mode: "edit", edit, before: edit, ship: null, copied });
  };

  /**
   * Enter in the search box. A barcode scanner types the text and presses Enter, so text that is one reference or one
   * tracking number opens that shipment. The page asks the store too, because the list holds only a part of the finished
   * ones. Two shipments can share one tracking number, and then the list shows them.
   */
  const scan = async (text: string) => {
    const code = codeOf(text);
    if (!code) return;
    if (busy || working.current) {
      setNotice({ tone: "error", title: [code, "is not open"].join(" "), text: "Another change still waits. Scan it again after that." });
      return;
    }
    const row = withReference(rows, code) ?? (showSamples ? scanned(rows, code)[0] : undefined);
    if (row) {
      setQ("");
      void openShip(row);
      return;
    }
    const at = turn();
    setOpening(code);
    try {
      const byReference = await readByCode(door, "reference", text);
      const stored = byReference.length ? byReference.slice(0, 1) : await readByCode(door, "tracking", text);
      if (at !== openRun.current) return;
      setOpening(null);
      // The list also finds a number that another door stored in mixed letters, and the read of the store does not.
      const found = byReference.length ? stored.map(shipRowOf) : distinct([...stored.map(shipRowOf), ...scanned(real, code)]);
      if (found.length === 1) {
        setQ("");
        void openShip(found[0]);
      } else if (found.length) {
        setRecords((all) => distinct([...(all ?? []), ...stored]));
        setQ(code);
        setShow("all");
        setNotice({ tone: "warning", title: [numberText(found.length), "shipments have the tracking number", code].join(" "), text: "Open the right one from the list." });
      } else setMissed(code);
    } catch {
      if (at !== openRun.current) return;
      setOpening(null);
      setNotice({ tone: "error", title: [code, "could not be looked up"].join(" "), text: "Check the connection, then press Enter again." });
    }
  };
  const onSearchKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === "Enter" && !e.nativeEvent.isComposing && e.target instanceof HTMLInputElement) void scan(e.target.value);
  };

  /** Ask the page for one file. It goes to the form that was open at the click, and to no other shipment. */
  const pickFile = (field: PickField) => {
    if (!door.pickFile || picking || busy || !open) return;
    const held = open.mode === "edit" ? open.edit[field] : field === "proof" && !sample ? boxes.deliver.proof : null;
    if (!held || held.length + (open.mode === "view" ? open.form.proof.length : 0) >= MAX_FILES) return;
    pickRun.current += 1;
    const at = pickRun.current;
    uploading.current = true;
    setPicking(field);
    setPickError(null);
    // No wait before the door call: the click of the member must reach the page at once, so the picker opens.
    let asked: Promise<PickedFile | null>;
    try {
      asked = door.pickFile({ object: "shipment", field, accept: FILE_TYPES });
    } catch (e) {
      asked = Promise.reject(e);
    }
    asked.then(
      (file) => {
        if (at !== pickRun.current) return;
        uploading.current = false;
        setPicking(null);
        if (!file) return;
        const item = { key: newKey(), id: file.id, name: file.name, mime: file.mime, size: file.size };
        if (open.mode === "view") setBoxes((b) => ({ ...b, deliver: { ...b.deliver, proof: [...b.deliver.proof, item] } }));
        else setOpen((o) => (o?.mode !== "edit" ? o : { ...o, edit: { ...o.edit, [field]: [...(o.edit[field] ?? []), item] } }));
      },
      (e: unknown) => {
        if (at !== pickRun.current) return;
        uploading.current = false;
        setPicking(null);
        setPickError({ field, text: e instanceof Error && e.message ? e.message : "The file did not upload. Try again." });
      },
    );
  };

  /** Read the next lines of a long history. A shipment that changed or closed in the meantime keeps its own lines. */
  const readOlder = async () => {
    if (open?.mode !== "view" || !ship?.id || sample || loadingOlder || busy) return;
    const { id, eventCount } = ship;
    const at = openRun.current;
    setLoadingOlder(true);
    try {
      const older = linesOf(await readLines(door, id, ship.lines.length));
      if (at !== openRun.current) return;
      setOpen((o) => {
        if (o?.mode !== "view" || o.form.id !== id || o.form.eventCount !== eventCount) return o;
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
  /** True when the page still shows what the write `at` started from, or the page of the same shipment. */
  const stillOpen = (o: Open | null, id: string | null, at: number) => openRun.current === at || (!!id && o?.mode === "view" && o.form.id === id);

  /**
   * Show a shipment after the write `at`, or the list when it is gone. The member can go away while the card waits, and
   * the end of the write must not replace what is open then. A leave question of before is out of date.
   *
   * Answers true when a file that still uploads lost its form, so the notice must say it.
   *
   * `stay`: the write did not go. An open editor then keeps its boxes, and a page keeps its tab while the shipment takes it.
   */
  const showAfter = (next: ShipForm | null, id: string | null, at: number, stay = false): boolean => {
    if (openRun.current === at) setLeaving(null);
    // The delivery form is gone, so a file that still uploads for it has no place.
    const formGone = openRun.current === at && (!next || !allows(next, "deliver"));
    const lostFile = formGone && uploading.current;
    if (formGone) dropPick();
    setOpen((o) => {
      if (!stillOpen(o, id, at)) return o;
      if (!next) return null;
      if (stay && o?.mode === "edit") return { ...o, ship: next };
      return stay && o?.mode === "view" && o.tab && allows(next, o.tab) ? { mode: "view", form: next, tab: o.tab } : viewOf(next);
    });
    return lostFile;
  };

  /**
   * Read the shipment again just before a write, and after a write with no clear answer. When it changed, write nothing:
   * show it as it is now, and say what happened. Answers true when it is as the page read it. A new one needs no check.
   *
   * `state` is `before` for the check of a click, `unsure` after a lost answer, and `refused` when the store took another
   * change first. The words of each one come from `staleNotice` of `data.ts`.
   *
   * Each update also names `files`, so the platform refuses the write when the shipment changed before Approve
   * (`record_changed`). And each new line names its `slot`, so the store refuses the second of two changes that rest on
   * one shipment.
   */
  const checkFresh = async (w: Write, at: number, state: "before" | "unsure" | "refused"): Promise<boolean> => {
    const { before } = w;
    if (!before?.id) return true;
    const { id, reference } = before;
    let read: Fresh | null = null;
    try {
      read = await readShipment(door, id);
    } catch {
      setNotice(sent.current.has(id)
        ? { tone: "error", title: ["The change to", reference, "may be saved"].join(" "), text: READ_FAILED }
        : { tone: "error", title: [reference, "could not be checked"].join(" "), text: "Nothing is saved. Check the connection, then try again." });
      return false;
    }
    if (!changedSince(before, read?.form ?? null)) return true;
    patch(id, read?.record ?? null);
    lost.current.delete(id);
    if (!read) {
      sent.current.delete(id);
      const lostFile = showAfter(null, id, at);
      setNotice(withLostFile({ tone: "error", title: [reference, "is not in the app any more"].join(" "), text: "Another member took it out. Nothing is saved." }, lostFile));
      return false;
    }
    const fresh = read.form;
    const again = sentBefore(sent.current.get(id) ?? [], w.plan);
    const ends = settleOpen(id, fresh, state === "unsure" ? w.plan : null);
    const end = staleNotice({ ...w, before }, state, ends, fresh, again);
    const lostFile = showAfter(fresh, id, at, !end.held && (!!w.draft || end.keep));
    if (openRun.current === at) {
      setTried(null);
      setBoxes((b) => settledBoxes(b, before, fresh, ends.clear, end.held ? undefined : w.draft));
    }
    setNotice(withLostFile(end.notice, lostFile));
    return false;
  };

  interface Write extends Omit<Checked, "before"> {
    /** The shipment as the page read it, or null for a new one. */
    before: ShipForm | null;
    done: Notice;
    /** A last check before the send. It answers false after it told the member why. */
    guard?: (key: string) => Promise<boolean>;
  }

  /** The one way of each write: check the shipment, send ONE write, read again, and say what happened. */
  const write = async (w: Write) => {
    if (working.current) return;
    working.current = true;
    const at = openRun.current;
    const key = w.before?.id ?? ["new", at].join("-");
    setLeaving(null);
    setBusy(true);
    setNotice(null);
    try {
      if (!(await checkFresh(w, at, "before"))) return;
      if (w.guard && !(await w.guard(key))) return;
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
        // The store took the change of another member first. Show the shipment as it is now.
        if (movedOn(res.message) && !(await checkFresh(w, at, "refused"))) return;
        setNotice(notSaved(res.message, w.what));
        return;
      }
      // The write landed. When the read after it fails, the page closes the shipment and says that it is saved, because
      // what it shows is out of date, and a second save of a new one would make it twice.
      const id = w.before?.id ?? createdId(res.data);
      const fresh = id ? await readShipment(door, id).catch(() => null) : null;
      if (id && fresh) patch(id, fresh.record);
      else void load();
      const rest = w.draft && w.boxes ? clearBox(w.boxes, w.draft.action) : noBoxes();
      const next = fresh?.form ?? null;
      if (openRun.current === at) {
        setTried(null);
        const { draft } = w;
        if (draft && next) setBoxes((b) => fitBoxes(clearBox(b, draft.action), next));
      }
      const lostFile = showAfter(next, id, at);
      if (res.edited) {
        setNotice(withLostFile({ tone: "error", title: ["Check", next?.reference ?? ""].join(" ").trim(), text: FIRST_SAVE_TEXT }, lostFile));
        return;
      }
      if (!next) {
        const typed = typedIn(rest).length ? "What you entered under the other tabs is not kept." : "";
        setNotice(withLostFile({ ...w.done, text: ["It is saved, but the page could not read it again. Open it from the list to check it.", typed].filter(Boolean).join(" ") }, lostFile));
        return;
      }
      // An earlier write that landed late shows in this read. A change of the shipment took its place, so there is no news then.
      const early = w.before ? earlyText(settleOpen(key, next, null)) : "";
      const gone = goneText(rest, next);
      setNotice(withLostFile(early && !w.draft ? { tone: "error", title: ["Check", next.reference].join(" "), text: [[w.done.title, "."].join(""), early].join(" ") }
        : { ...w.done, tone: gone ? "warning" : w.done.tone, text: [w.done.text, gone].filter(Boolean).join(" ") || undefined }, lostFile));
    } catch {
      if (openRun.current === at) setLeaving(null);
      setNotice({ tone: "error", title: [w.what, "may not be saved"].join(" "), text: "The connection dropped. Open the shipment from the list to check, then try again." });
    } finally {
      working.current = false;
      setBusy(false);
    }
  };

  const author = (): Author => ({ name: me?.name || myEmail, email: myEmail, now: Date.now() });

  /** The shipment that holds the reference of the editor already, or null. A create whose answer was lost can hold it itself. */
  const takenBy = (edit: EditForm) => (!edit.id && lost.current.has(["new", openRun.current].join("-")) ? null : withReference(real, edit.reference, edit.id));

  const save = () => {
    if (open?.mode !== "edit" || busy || picking || left <= 0) return;
    const { edit, ship: before } = open;
    setTried("edit");
    const count = Object.keys(editProblems(edit, takenBy(edit))).length;
    const plan = savePlan(edit, author());
    if (!plan || count) {
      setNotice({ tone: "error", title: "The shipment is not saved yet", text: !plan ? NO_VIEWER : ["Fix", count === 1 ? "the field" : "the fields", "marked in red, then try again."].join(" ") });
      return;
    }
    const reference = codeOf(edit.reference);
    void write({
      before, plan, what: reference, done: { tone: "success", title: [reference, before ? "is saved" : "is booked"].join(" ") },
      // The list can miss a shipment: it has a limit, and another member can book one. So ask the store too.
      guard: async (key) => {
        if ((before && codeOf(before.reference) === reference) || lost.current.has(key)) return true;
        let other: Row | undefined;
        try {
          other = (await readByCode(door, "reference", edit.reference)).find((r) => String(r.id) !== edit.id);
        } catch {
          setNotice({ tone: "error", title: ["The reference", reference, "could not be checked"].join(" "), text: "Nothing is saved. Check the connection, then try again." });
          return false;
        }
        if (!other) return true;
        patch(String(other.id), other);
        setNotice({ tone: "error", title: [reference, "is not saved"].join(" "), text: takenText(String(other.customer ?? "")) });
        return false;
      },
    });
  };

  /** One change of a saved shipment. A sample changes on this page only. */
  const onSend = (draft: Draft) => {
    if (!ship || busy || working.current || (draft.action === "deliver" && picking)) return;
    setTried(draft.action);
    const by = author();
    if (!myEmail) {
      setNotice({ tone: "error", title: "Nothing is saved", text: NO_VIEWER });
      return;
    }
    if (Object.keys(draftProblems(ship, draft, by.now)).length) return;
    const plan = changePlan(ship, draft, by);
    if (!plan) return;
    const done = changeDone(ship, plan, draft);
    if (sample) {
      const next = afterPlan(ship, plan);
      const rest = clearBox(boxes, draft.action);
      setSamples(sampleSet.map((f) => (f.id === next.id ? next : f)));
      setOpen(viewOf(next));
      setTried(null);
      setBoxes(fitBoxes(rest, next));
      setNotice({ ...done, text: [done.text, goneText(rest, next), "Nothing is saved, because this is a sample."].filter(Boolean).join(" ") });
      return;
    }
    if (left <= 0) return;
    void write({ before: ship, plan, draft, boxes, done, what: ["The change to", ship.reference].join(" ") });
  };

  // ── the header of the app: the page, or what is open and its actions ────────
  const actions = !open ? (
    <Button variant="primary" size="sm" icon="Plus" disabled={busy || !loaded} onClick={() => leave(() => startNew())}>New shipment</Button>
  ) : open.mode === "edit" ? (
    <>
      <span role="status" className="hidden text-xs text-muted-foreground @[48rem]:inline">
        {slow ? "Approve the change in the card under the app" : picking ? "Waiting for the file" : dirty ? "Not saved yet" : ""}
      </span>
      <Button variant="primary" size="sm" icon="Check" loading={busy} disabled={busy || !!picking || left <= 0} onClick={save}>
        {open.ship ? "Save changes" : "Book it"}
      </Button>
    </>
  ) : sample ? (
    <Button variant="secondary" size="sm" icon="Plus" disabled={busy || !loaded} onClick={() => leave(() => startNew(copyOfSample(open.form), true))}>Book one like this</Button>
  ) : myEmail ? (
    <Button variant="secondary" size="sm" icon="Pencil" disabled={busy} onClick={() => leave(() => {
      const edit = editFormOf(open.form);
      setOpen({ mode: "edit", edit, before: edit, ship: open.form, copied: false });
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
            ? "Reload the page to make more changes. A reload drops any text and any file that is not saved, so copy the text first."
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
            <AlertDescription>
              {editing ? "Your changes are not saved, and they are lost when you leave. So is a file that still uploads."
                : "The words and the files that you added are not saved, and they are lost when you leave."}
            </AlertDescription>
          </div>
          <div className="flex shrink-0 flex-wrap gap-2">
            <Button variant="ghost" size="sm" onClick={() => setLeaving(null)}>{editing ? "Keep editing" : "Keep writing"}</Button>
            <Button variant="destructive" size="sm" onClick={() => { const then = leaving; setLeaving(null); then?.(); }}>Leave and lose the changes</Button>
          </div>
        </div>
      </Alert>
    </InView>
  ) : null;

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
              <AlertTitle>The shipments did not load</AlertTitle>
              <AlertDescription>{failed} Check the connection, then try again.</AlertDescription>
            </div>
            <Button variant="secondary" size="sm" icon="RotateCw" onClick={() => void load()}>Try again</Button>
          </div>
        </Alert>
      ) : null}
      {capped.open ? (
        <Alert icon="Info">
          <div className="min-w-0">
            <AlertTitle>Only 2,000 shipments with work left show</AlertTitle>
            <AlertDescription>The app holds more of them than one page reads. These are the ones that are due first, and the counts, the Today page and the search cover them only. To open any other one, enter its whole reference or tracking number in the search and press Enter.</AlertDescription>
          </div>
        </Alert>
      ) : null}
      {showSamples ? (
        <Alert icon="Sparkles">
          <div className="flex min-w-0 flex-1 flex-col gap-2 @[48rem]:flex-row @[48rem]:items-center @[48rem]:justify-between">
            <div className="min-w-0">
              <AlertTitle>These are sample shipments</AlertTitle>
              <AlertDescription>Open one to move it on, report a problem or mark it delivered. Nothing in a sample is saved. Your first shipment takes their place.</AlertDescription>
            </div>
            <div className="flex shrink-0 gap-2">
              <Button variant="ghost" size="sm" onClick={() => leave(() => { setSamplesHidden(true); setOpen(null); })}>Hide samples</Button>
            </div>
          </div>
        </Alert>
      ) : null}
    </>
  );

  const loading = (
    <div className="flex flex-col gap-4" aria-busy="true" aria-label="Loading the shipments">
      <p role="status" className="text-xs text-muted-foreground">Reading the records. New is off until they load.</p>
      <div className="grid grid-cols-2 gap-3 @[40rem]:grid-cols-3 @[64rem]:grid-cols-5">{[0, 1, 2, 3, 4].map((i) => <Skeleton key={i} className="h-20" />)}</div>
      <Skeleton className="h-9" />
      <Skeleton className="h-64" />
    </div>
  );

  const badges = (r: ShipRow) => badgesOf(r, today).map((b) => <Badge key={b.label} variant={b.tone}>{b.label}</Badge>);
  const route = (r: ShipRow) => [r.origin || "Unknown", "to", r.destination || "unknown"].join(" ");
  const sampleBadge = (r: ShipRow) => (r.sample ? <Badge variant="outline">Sample</Badge> : null);
  /** The day that matters on a row: the delivery, or the due day. */
  const dayOf = (r: ShipRow) => (isDelivered(r) ? ["Delivered", whenText(r.deliveredAt)].join(" ") : dueText(r, today));
  const dayClass = (r: ShipRow) => (isLate(r, today) ? "font-medium text-destructive" : isDueToday(r, today) ? "font-medium text-foreground" : "text-muted-foreground");

  /** The shipments as a list on a phone, and as a table on a wide page. */
  const listOf = (list: ShipRow[]) => (
    <>
      <div className="flex flex-col gap-2 @[64rem]:hidden">
        <ul className="flex flex-col divide-y divide-border rounded-xl border border-border bg-card" aria-label="Shipments">
          {list.slice(0, phoneRows).map((r) => (
            <li key={r.id}>
              <button type="button" disabled={busy} onClick={() => void openShip(r)}
                className="flex w-full flex-col gap-1.5 px-3 py-3 text-left hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring disabled:opacity-60">
                <span className="flex w-full items-start justify-between gap-3">
                  <span className="min-w-0 break-words text-sm font-medium text-foreground">{r.customer || "No customer yet"}</span>
                  <span className="shrink-0 text-xs text-muted-foreground">{r.reference}</span>
                </span>
                <span className="text-xs text-muted-foreground">{[route(r), r.carrier].filter(Boolean).join(" · ")}</span>
                <span className="flex w-full flex-wrap items-center justify-between gap-x-3 gap-y-1 text-xs">
                  <span className={dayClass(r)}>{dayOf(r)}</span>
                  <span className="flex flex-wrap items-center gap-1">{sampleBadge(r)}{badges(r)}</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
        {list.length > phoneRows ? (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs text-muted-foreground">{["The first", numberText(phoneRows), "of", numberText(list.length), "shipments show. Search to find the others."].join(" ")}</p>
            <Button variant="secondary" size="sm" onClick={() => setPhoneRows((n) => n + PHONE_ROWS)}>Show more shipments</Button>
          </div>
        ) : null}
      </div>
      <div className="hidden @[64rem]:block">
        <DataTable
          pageSize={25}
          filterable={false}
          onRowClick={busy ? undefined : (row) => void openShip(row as unknown as ShipRow)}
          columns={[
            {
              key: "customer", header: "Shipment", minWidth: "14rem",
              cell: ({ row }: { row: ShipRow }) => (
                <span className="flex min-w-0 flex-col gap-0.5">
                  {/* The customer is the keyboard way into the row: the click of a table row reaches no key. */}
                  <button type="button" disabled={busy} onClick={(e) => { e.stopPropagation(); void openShip(row); }}
                    className="rounded-sm text-left font-medium text-foreground hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60">
                    {row.customer || "No customer yet"}
                  </button>
                  <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">{row.reference}{sampleBadge(row)}</span>
                </span>
              ),
            },
            {
              key: "destination", header: "Route", cell: ({ row }: { row: ShipRow }) => (
                <span className="flex min-w-0 flex-col gap-0.5">
                  <span className="text-foreground">{route(row)}</span>
                  <span className="text-xs text-muted-foreground">{row.lastPlace ? ["Last at", row.lastPlace].join(" ") : ""}</span>
                </span>
              ),
            },
            {
              key: "carrier", header: "Carrier", cell: ({ row }: { row: ShipRow }) => (
                <span className="flex min-w-0 flex-col gap-0.5">
                  <span className={row.carrier ? "text-foreground" : "text-muted-foreground"}>{row.carrier || "No carrier yet"}</span>
                  <span className="text-xs text-muted-foreground">{row.tracking}</span>
                </span>
              ),
            },
            { key: "due", header: "Due", cell: ({ row }: { row: ShipRow }) => <span className={dayClass(row)}>{dayOf(row)}</span> },
            { key: "stage", header: "Stage", sortable: false, cell: ({ row }: { row: ShipRow }) => <span className="flex flex-wrap items-center gap-1">{badges(row)}</span> },
          ]}
          data={list as unknown as Row[]}
        />
      </div>
    </>
  );

  const cutHint = capped.open ? "Of the first 2,000" : undefined;
  const tiles = (
    <div className="grid grid-cols-2 gap-3 @[40rem]:grid-cols-3 @[64rem]:grid-cols-5">
      <StatTile label="Moving" icon="Truck" value={numberText(summary.moving)} hint={cutHint ?? "Not delivered yet"} className="col-span-2 @[40rem]:col-span-1" />
      <StatTile label="Late" icon="CalendarClock" value={numberText(summary.late)} hint={cutHint ?? (summary.late ? "Past the due date" : "Nothing is late")} />
      <StatTile label="Problem" icon="TriangleAlert" value={numberText(summary.problem)} hint={cutHint ?? (summary.problem ? "Not solved yet" : "Nothing is stuck")} />
      <StatTile label="Due today" icon="Clock" value={numberText(summary.today)} hint={cutHint ?? "To deliver today"} />
      <StatTile label="Delivered" icon="CircleCheck" value={numberText(summary.delivered)} hint="In all" />
    </div>
  );

  const chips: readonly { id: Show; label: string; count: number }[] = [
    { id: "moving", label: "Moving", count: summary.moving }, { id: "late", label: "Late", count: summary.late }, { id: "problem", label: "Problem", count: summary.problem },
    { id: "today", label: "Due today", count: summary.today }, { id: "delivered", label: "Delivered", count: summary.delivered }, { id: "all", label: "All", count: summary.all },
  ];
  const filterBar = (
    <div ref={listBox} onKeyDown={onSearchKey}>
      <FilterBar
        search={q}
        onSearchChange={(text) => { setQ(text); setMissed(null); setPhoneRows(PHONE_ROWS); }}
        searchPlaceholder="Search or scan a shipment"
        filters={chips.map((c) => ({ id: c.id, label: c.label, count: c.count, active: show === c.id }))}
        onFilterToggle={(id) => { setShow(id as Show); setPhoneRows(PHONE_ROWS); }}
        sort={{ options: [{ id: "action", label: "Needs action first" }, { id: "due", label: "Due date" }, { id: "reference", label: "Reference" }], value: sort, onChange: setSort }}
      />
    </div>
  );
  const missedView = missed ? (
    <Alert icon="SearchX">
      <div className="flex min-w-0 flex-1 flex-col gap-2 @[48rem]:flex-row @[48rem]:items-center @[48rem]:justify-between">
        <div className="min-w-0">
          <AlertTitle className="break-words">{["No shipment has the reference or the tracking number", missed].join(" ")}</AlertTitle>
          <AlertDescription>Check it, or book a shipment with this reference.</AlertDescription>
        </div>
        <div className="flex shrink-0 gap-2">
          <Button variant="primary" size="sm" icon="Plus" disabled={busy || !loaded} onClick={() => { setQ(""); startNew(newShipment(missed)); }}>Book it</Button>
        </div>
      </div>
    </Alert>
  ) : null;
  const doneCut = capped.done && (show === "delivered" || show === "all" || !!q.trim()) ? (
    <p className="text-xs text-muted-foreground">
      {["The newest", numberText(DONE_PAGES * 100), "of", numberText(doneCount), "finished shipments are in this list. To open an older one, enter its whole reference or tracking number and press Enter."].join(" ")}
    </p>
  ) : null;

  const samplesButton = !real.length && samplesHidden ? <Button variant="ghost" size="sm" onClick={() => setSamplesHidden(false)}>Show the samples</Button> : null;
  const shipmentsPage = rows.length ? (
    <>
      {tiles}
      {filterBar}
      {missedView}
      {doneCut}
      {shown.length ? listOf(shown) : missed ? null : (
        <EmptyState icon="SearchX" title="No shipment matches here"
          description={q.trim() && matches.length ? [plural(matches.length, "shipment", "shipments"), "outside this filter", matches.length === 1 ? "matches." : "match."].join(" ") : "Change the search or the filter. To open a shipment by its reference or its tracking number, press Enter."}
          action={q.trim() && matches.length ? <Button variant="secondary" size="sm" onClick={() => setShow("all")}>Search in all shipments</Button>
            : <Button variant="secondary" size="sm" onClick={() => { setQ(""); setShow("all"); }}>Clear the search and the filter</Button>} />
      )}
    </>
  ) : failed ? null : (
    <EmptyState icon="Truck" title="No shipments yet"
      description="Book each shipment with its reference, its customer and its due date. Then move it on here, and the app says which ones are late or need a call."
      action={(
        <div className="flex flex-wrap justify-center gap-2">
          {samplesButton}
          <Button variant="primary" size="sm" icon="Plus" disabled={busy || !loaded} onClick={() => startNew()}>New shipment</Button>
        </div>
      )} />
  );

  const section = (title: string, text: string, icon: string, list: ShipRow[]) => (list.length ? (
    <Card role="region" aria-label={title}>
      <CardHeader>
        <CardTitle className="flex items-center gap-2"><Icon name={icon} size={16} className="shrink-0" />{[title, ["(", numberText(list.length), ")"].join("")].join(" ")}</CardTitle>
        <CardDescription>{text}</CardDescription>
      </CardHeader>
      <CardContent>
        <ul className="flex flex-col divide-y divide-border">
          {list.map((r) => (
            <li key={r.id}>
              <button type="button" disabled={busy} onClick={() => void openShip(r)}
                className="flex w-full flex-col gap-1 rounded-md px-2 py-3 text-left hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring disabled:opacity-60">
                <span className="flex w-full flex-wrap items-start justify-between gap-x-3 gap-y-1">
                  <span className="min-w-0 break-words text-sm font-medium text-foreground">{r.customer || "No customer yet"}</span>
                  <span className="flex flex-wrap items-center gap-1">{sampleBadge(r)}{badges(r).slice(isDueToday(r, today) || isLate(r, today) ? 1 : 0)}</span>
                </span>
                <span className="text-xs text-muted-foreground">
                  {[r.reference, route(r)].join(" · ")}
                  <span className={dayClass(r)}>{[" ·", dayOf(r)].join(" ")}</span>
                </span>
                <span className="flex min-w-0 items-start gap-1.5 text-sm text-foreground">
                  <Icon name="ArrowRight" size={14} className="mt-0.5 shrink-0 text-muted-foreground" />
                  <span className="min-w-0 break-words">{nextStep(r, today)}</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  ) : null);
  const acts = lists.late.length + lists.problem.length + lists.due.length;
  const todayPage = acts ? (
    <>
      <p className="text-sm text-foreground">
        {[plural(acts, "shipment needs", "shipments need"), "you today:", [lists.late.length ? [numberText(lists.late.length), "late"].join(" ") : "",
          lists.problem.length ? plural(lists.problem.length, "problem", "problems") : "", lists.due.length ? [numberText(lists.due.length), "due today"].join(" ") : ""].filter(Boolean).join(", ")].join(" ").concat(".")}
      </p>
      {section("Late", "The due date is past. Start here.", "CalendarClock", lists.late)}
      {section("Problems", "Each one waits for an answer from you.", "TriangleAlert", lists.problem)}
      {section("Due today", "Each one must arrive today.", "Clock", lists.due)}
    </>
  ) : failed ? null : (
    <EmptyState icon="CircleCheck" title="Nothing needs you today"
      description={summary.moving ? [plural(summary.moving, "shipment is", "shipments are"), "on the way. None is late, has a problem or is due today."].join(" ") : "A shipment shows here when it is late, has a problem or is due today."}
      action={rows.length ? undefined : samplesButton ?? undefined} />
  );

  const listPage = records === null ? loading : (
    <div className="flex flex-col gap-4">
      {head}
      {page === "today" ? todayPage : shipmentsPage}
    </div>
  );

  const detailPage = open ? (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Button variant="ghost" size="sm" icon="ArrowLeft"
          onClick={() => leave(() => (open.mode === "edit" && open.ship ? setOpen(viewOf(open.ship)) : toList()))}>
          {open.mode === "edit" && open.ship ? "Back to the shipment" : page === "today" ? "Today" : "All shipments"}
        </Button>
        <span className={editing ? "text-xs text-muted-foreground @[48rem]:hidden" : "text-xs text-muted-foreground"} role="status">
          {slow ? "Approve the change in the card under the app" : ""}
        </span>
      </div>
      {leavingView}
      {budgetView}
      {noticeView}
      {open.mode === "edit" ? (
        <ShipEditor form={open.edit} copied={open.copied} earlierProof={open.ship?.earlierProof ?? []} due={open.ship ? open.ship.due : null} today={today} problems={tried === "edit" ? editProblems(open.edit, takenBy(open.edit)) : {}} busy={busy}
          door={door} picking={picking} pickError={pickError} onPick={pickFile} onSkipPick={dropPick}
          onChange={(change) => setOpen((o) => (o?.mode === "edit" ? { ...o, edit: change(o.edit) } : o))} />
      ) : (
        <ShipView key={open.form.id} form={open.form} sample={sample} today={today} now={now} door={door} busy={busy} canWrite={sample || left > 0} block={myEmail ? null : NO_VIEWER}
          tab={open.tab} onTab={(tab) => { setTried(null); setOpen((o) => (o?.mode === "view" ? { ...o, tab } : o)); }} boxes={boxes} onBoxes={setBoxes}
          tried={tried === "edit" ? null : tried} onSend={onSend} picking={picking} pickError={pickError} onPick={pickFile} onSkipPick={dropPick}
          onOlder={open.end ? undefined : () => void readOlder()} loadingOlder={loadingOlder} />
      )}
    </div>
  ) : null;

  const openTitle = !open ? undefined : open.mode === "edit" ? (open.ship ? open.ship.reference : "New shipment") : [open.form.reference, sample ? "(sample)" : ""].filter(Boolean).join(" ");

  return (
    <AppShell
      title="Shipment tracker"
      nav={[
        { id: "shipments", label: "Shipments", icon: "Truck", meta: summary.moving ? String(summary.moving) : undefined },
        { id: "today", label: "Today", icon: "CalendarClock", meta: summary.act ? String(summary.act) : undefined },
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
