import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";

import {
  Alert, AlertDescription, AlertTitle, AppShell, Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, DataTable, EmptyState,
  FilterBar, Icon, Skeleton, StatTile, useChangesLeft, useMe,
} from "@cc/ui/blocks";
import type { PickedFile, Row, StudioDataDoor } from "@cc/ui/blocks";

import {
  MAX_FILES, NO_VIEWER, afterPlan, cancelOrderPlan, changedSince, createdId, distinct, editFormOf, editProblems, holdsPlan, lineText, movedOn, movesOf, newKey, newPart, orderPlan, partFormOf,
  partRowOf, partWithNumber, sameBoxes, sameDraft, savePlan, stockDone, stockPlan, takenText, viewerEmail, whoseChange,
  type Author, type EditForm, type OrderDraft, type PartForm, type PartRow, type Plan, type StockDraft, type Whose,
} from "./data";
import { FIRST_SAVE_TEXT, READ_FAILED, sendOnce, type LostWrites } from "./lost";
import { FILE_TYPES, PHOTO_TYPES, PartEditor, type PickField } from "./editor";
import {
  isLate, isLow, isOnOrder, isOut, isoDay, numberText, orderText, partNumber, quantityText, readQuantity, reorderGroups, stockBadge, summaryOf, toReorder, urgency,
  type MoveKind,
} from "./parts";
import { copyOfSample, isSampleId, sampleForms, sampleRows } from "./samples";
import { OrderForm, PartView, rupees, type DraftPart } from "./view";

/** The most pages that one read takes: 20 pages of 100 rows. */
const MAX_PAGES = 20;
/** The most rows that one read shows. */
export const MAX_ROWS = MAX_PAGES * 100;
/** The lines of the history that one read takes. The page shows the newest ones first, and reads older ones on a click. */
const MOVES_READ = 100;
/** The pause between two pages of one long read. */
const PACE_MS = 80;
/** The largest offset of a read of the store. */
const MAX_OFFSET = 10_000;
/** The parts that the list of a phone shows at first, and the parts that one more click adds. */
const PHONE_ROWS = 100;
/** A list older than this is read again when the member comes back to it. */
const STALE_MS = 30_000;

/**
 * The rows of a list action, page by page: the door serves at most 100 rows a call. After a full
 * read, one more read of one row tells if the store holds more rows than the page shows. It stops when `current` says that a
 * newer read started, because the two together would pass the call limit of the page. Null then.
 */
async function readPages(door: StudioDataDoor, action: string, current: () => boolean): Promise<{ rows: Row[]; more: boolean } | null> {
  const out: Row[] = [];
  for (let page = 0; page < MAX_PAGES; page += 1) {
    const rows = await door.read({ action, args: { limit: 100, offset: page * 100 } });
    if (!current()) return null;
    out.push(...rows);
    if (rows.length < 100) return { rows: distinct(out), more: false };
    // The page refuses a screen that makes more than 20 calls in a second, so a long list reads at an even pace.
    await new Promise((next) => setTimeout(next, PACE_MS));
    if (!current()) return null;
  }
  return { rows: distinct(out), more: (await door.read({ action, args: { limit: 1, offset: MAX_ROWS } })).length > 0 };
}

/** One page of the history of a part, the newest first. `part` and `position` are hot, so a long history opens too. */
function readMoves(door: StudioDataDoor, id: string, offset: number): Promise<Row[]> {
  return door.read({
    action: "object:part_move.list",
    args: { filter: [{ field: "part", op: "eq", value: id }], sort: { field: "position", dir: "desc" }, limit: MOVES_READ, offset },
  });
}

/** A part as the store holds it: the record for the list, and the form of its page. */
interface Fresh {
  record: Row;
  form: PartForm;
}

/** One part by its id, with the newest lines of its history. Null when the store does not hold it. */
async function readPart(door: StudioDataDoor, id: string): Promise<Fresh | null> {
  let record: Row | undefined;
  try {
    record = (await door.read({ action: "object:part.get", args: { id } })).find((r) => String(r?.id) === id);
  } catch (e) {
    // The door says that a record is gone in words only. Any other failure is a failed read.
    if (e instanceof Error && /record is gone/i.test(e.message)) return null;
    throw e;
  }
  return record ? { record, form: partFormOf(record, movesOf(await readMoves(door, id, 0))) } : null;
}

/** The parts of the store that hold a number. A part that another door stored can hold small letters. */
function readByNumber(door: StudioDataDoor, typed: string): Promise<Row[]> {
  const values = [...new Set([partNumber(typed), typed.trim()])];
  return door.read({ action: "object:part.list", args: { filter: [{ field: "number", op: "in", value: values }], limit: 2, offset: 0 } });
}

/** What is open: one part on its page, or one part in the editor. `part` is the saved part of the editor, or null for a new one. */
type Open =
  | { mode: "view"; form: PartForm; start: MoveKind; end?: boolean }
  | { mode: "edit"; edit: EditForm; before: EditForm; part: PartForm | null; copied: boolean };

const viewOf = (form: PartForm, start: MoveKind = "out"): Open => ({ mode: "view", form, start });
const openId = (o: Open | null): string | undefined => (!o ? undefined : o.mode === "view" ? o.form.id : o.part?.id);

/** The result of the last action, shown at the top of the page. A screen sits in a frame as tall as its content, so a
 * toast or a dialog of the frame can draw out of sight: each result and each question stays in the page. */
type Notice = { tone: "success" | "error"; title: string; text?: string };

/** The words of a write that did not land, with the next step. */
function notSaved(message: string | undefined, what: string): Notice {
  const title = [what, "is not saved"].join(" ");
  if (/declined/i.test(message ?? "")) return { tone: "error", title, text: "You declined the change. Do it again when you are ready." };
  if (/this number already/i.test(message ?? "")) return { tone: "error", title, text: takenText("") };
  return { tone: "error", title, text: [message ?? "The change did not go through.", "Try again."].join(" ") };
}

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
/** What a refused write says about the typed text: words, or a function of the part as it is now. */
type Dropped = string | ((fresh: PartForm) => string);
const KEPT = "What you typed is still here.";
/** One write that this page sent. `draft` holds the boxes of a change of the stock. */
interface Sent {
  plan: Plan;
  draft?: StockDraft;
}
/** The words of a page that shows a part after an answer was lost, when nobody can say whose change it is. */
const SHOWN_NOW = "The connection dropped during your last change. The page now shows what is stored.";
const LOOKS_FIRST = "Try again: the page looks for it first, so it is not stored twice.";
const NO_DRAFTS: Record<DraftPart, boolean> = { stock: false, order: false };

type PageId = "parts" | "reorder";
type Show = "all" | "low" | "out" | "order";

export default function Screen({ door }: { door: StudioDataDoor }) {
  const me = useMe();
  const myEmail = viewerEmail(me);
  const [now, setNow] = useState(() => Date.now());
  const today = isoDay(now);

  const [records, setRecords] = useState<Row[] | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  // True after the first read that worked. Before it, the page does not know which numbers are taken.
  const [loaded, setLoaded] = useState(false);
  // True when the store holds more parts than one read takes.
  const [capped, setCapped] = useState(false);
  const [page, setPage] = useState<PageId>("parts");
  const [open, setOpen] = useState<Open | null>(null);
  // The words of a part that loads now, so a click or a scan shows at once that it worked.
  const [opening, setOpening] = useState<string | null>(null);
  const [tried, setTried] = useState(false);
  const [busy, setBusy] = useState(false);
  const [samplesHidden, setSamplesHidden] = useState(false);
  const [samples, setSamples] = useState<PartForm[] | null>(null);
  const [leaving, setLeaving] = useState<null | (() => void)>(null);
  // Which boxes of the page hold typed text that is not saved yet.
  const [drafts, setDrafts] = useState(NO_DRAFTS);
  // Changes after each change of the stock, so its boxes start empty.
  const [boxVersion, setBoxVersion] = useState(0);
  // True while the order form of the open part shows. `orderFor` is the part whose form shows on the reorder list.
  const [ordering, setOrdering] = useState(false);
  const [orderFor, setOrderFor] = useState<string | null>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [loadingOlder, setLoadingOlder] = useState(false);
  // A file that the page picks or uploads now. The save waits for it, so a part never goes without its file.
  const [picking, setPicking] = useState<PickField | null>(null);
  const [pickError, setPickError] = useState<string | null>(null);
  // The number of the last pick. A pick that the member skipped or left has an older number, and its file is dropped.
  const pickRun = useRef(0);
  // The number of the last open. A part that loads after the member went on has an older number, and it does not open.
  const openRun = useRef(0);
  // The number and the time of the last read of the list. A slow read never replaces a newer one.
  const loadRun = useRef(0);
  const loadedAt = useRef(0);
  const loadingNow = useRef(false);
  // True from the click of a write to its end. State changes at the next draw only, so a double click needs this.
  const working = useRef(false);
  const listBox = useRef<HTMLDivElement>(null);
  // The page counts the changes, and the app only asks. `slow` is true while an approval card waits.
  const { left, card: slow } = useChangesLeft(door, busy);
  // The writes whose answer was lost. The next save of the same form looks for its own before it sends anything (`lost.ts`).
  const lost = useRef<LostWrites>(new Map());
  // The changes of each part whose answer is not known. A change stays here until a read shows its end (`settle`).
  const sent = useRef<Map<string, Sent[]>>(new Map());
  const [stored, setStored] = useState<{ n: number; draft: StockDraft } | null>(null);
  const run = (plan: Plan, key: string) => sendOnce(door, lost.current, key, plan, ["number", "name", "added_by_email"], (records ?? []).map((r) => String(r.id)));

  const [q, setQ] = useState("");
  // The number of a scan that no part has. The list offers to add it.
  const [missed, setMissed] = useState<string | null>(null);
  const [show, setShow] = useState<Show>("all");
  const [sort, setSort] = useState("number");
  const [phoneRows, setPhoneRows] = useState(PHONE_ROWS);

  // The clock of "late": it moves each minute, so a page that stays open over midnight stays right.
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 60_000);
    return () => clearInterval(t);
  }, []);

  const load = useCallback(async (): Promise<void> => {
    loadRun.current += 1;
    const at = loadRun.current;
    loadingNow.current = true;
    try {
      const read = await readPages(door, "object:part.list", () => at === loadRun.current);
      if (!read || at !== loadRun.current) return;
      const { rows, more } = read;
      loadingNow.current = false;
      loadedAt.current = Date.now();
      setCapped(more);
      setRecords(rows);
      setLoaded(true);
      setFailed(null);
    } catch (e) {
      if (at !== loadRun.current) return;
      loadingNow.current = false;
      setFailed(e instanceof Error && e.message ? e.message : "The parts did not load.");
      setRecords((r) => r ?? []);
    }
  }, [door]);
  useEffect(() => {
    void load();
  }, [load]);

  /** Put one fresh part in the list, or take a part that is gone out of it. A read that runs now can hold the old one, so it starts again. */
  const patch = (id: string, record: Row | null) => {
    setRecords((all) => {
      if (!all) return all;
      if (!record) return all.filter((r) => String(r.id) !== id);
      return all.some((r) => String(r.id) === id) ? all.map((r) => (String(r.id) === id ? record : r)) : [...all, record];
    });
    if (loadingNow.current) void load();
  };

  // A success notice closes after 6 s. An error stays until the next action.
  useEffect(() => {
    if (notice?.tone !== "success") return;
    const t = setTimeout(() => setNotice(null), 6000);
    return () => clearTimeout(t);
  }, [notice]);

  const real = useMemo(() => (records ?? []).map((r) => partRowOf(r)), [records]);
  const showSamples = records !== null && !failed && real.length === 0 && !samplesHidden;
  const sampleSet = useMemo(() => samples ?? sampleForms(now, me), [samples, now, me]);
  const rows = useMemo(() => (showSamples ? sampleRows(sampleSet) : real), [showSamples, sampleSet, real]);
  const summary = useMemo(() => summaryOf(rows, today), [rows, today]);
  const groups = useMemo(() => reorderGroups(rows), [rows]);
  const waiting = useMemo(() => rows.filter(isOnOrder).sort((a, b) => (a.expectedOn || "9999").localeCompare(b.expectedOn || "9999") || a.number.localeCompare(b.number)), [rows]);

  const shown = useMemo(() => {
    const text = q.trim().toLowerCase();
    const list = rows.filter((r) => (show === "all" || (show === "low" ? isLow(r) : show === "out" ? isOut(r) : isOnOrder(r)))
      && (!text || [r.number, r.name, r.bin, r.supplier].join(" ").toLowerCase().includes(text)));
    return [...list].sort((a, b) => (sort === "name" ? a.name.localeCompare(b.name)
      : sort === "action" ? urgency(a, today) - urgency(b, today) : 0) || a.number.localeCompare(b.number));
  }, [rows, q, show, sort, today]);

  // ── open and leave ─────────────────────────────────────────────────────────
  const part = open?.mode === "view" ? open.form : null;
  const sample = isSampleId(openId(open));
  const dirty = open?.mode === "edit" && !same(open.edit, open.before);
  const drafting = drafts.stock || drafts.order;
  const onDraft = useCallback((which: DraftPart, typed: boolean) => setDrafts((d) => (d[which] === typed ? d : { ...d, [which]: typed })), []);
  const onListDraft = useCallback((typed: boolean) => onDraft("order", typed), [onDraft]);

  /** Stop the wait for a file. Its file reaches no part, also when the upload ends later. */
  const dropPick = () => {
    pickRun.current += 1;
    setPicking(null);
    setPickError(null);
  };

  /** Start on another part or page. Each load and each pick of before is out of date now. */
  const turn = () => {
    openRun.current += 1;
    dropPick();
    setTried(false);
    setOpening(null);
    setOrdering(false);
    setOrderFor(null);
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

  /**
   * Sort the open writes of a part by a fresh read of it. Only a write that can still land (`absent`) stays open. `just`
   * is the write that this click sent: its end is told apart from the end of an earlier one.
   */
  const settle = (id: string, fresh: PartForm, just: Plan | null) => {
    const by = { mine: [] as Sent[], other: [] as Sent[], absent: [] as Sent[], unknown: [] as Sent[] };
    let own: Whose | null = null;
    for (const one of sent.current.get(id) ?? []) {
      const whose = whoseChange(one.plan, fresh);
      if (one.plan === just) own = whose;
      else by[whose].push(one);
      if (whose === "mine" && one.draft) setStored({ n: Date.now(), draft: one.draft });
    }
    const open = (sent.current.get(id) ?? []).filter((one) => whoseChange(one.plan, fresh) === "absent");
    if (open.length) sent.current.set(id, open);
    else sent.current.delete(id);
    return { ...by, own };
  };
  type Settled = ReturnType<typeof settle>;

  /** The words about the earlier writes that a read settled. Empty when there are none. */
  const earlyText = ({ mine, other }: Settled, fresh: PartForm): string => {
    const name = (one: Sent) => lineText(one.plan, fresh.unit);
    // Two tries of one change stand for one place, so a stored one settles the others.
    return mine.length ? ["Your earlier change is stored: ", name(mine[0]), "."].join("")
      : other.length ? ["Your earlier change is not saved, because another one came first: ", name(other[0]), "."].join("") : "";
  };

  const openPart = async (row: { id: string; number: string }, start: MoveKind = "out") => {
    if (busy || working.current) return;
    const at = turn();
    if (isSampleId(row.id)) {
      const form = sampleSet.find((f) => f.id === row.id);
      if (form) setOpen(viewOf(form, start));
      return;
    }
    setOpening(row.number);
    try {
      const fresh = await readPart(door, row.id);
      if (at !== openRun.current) return;
      setOpening(null);
      patch(row.id, fresh?.record ?? null);
      if (!fresh) {
        setNotice({ tone: "error", title: ["Part", row.number, "is not in the app any more"].join(" "), text: "Another member took it out." });
        return;
      }
      lost.current.delete(row.id);
      const early = earlyText(settle(row.id, fresh.form, null), fresh.form);
      setOpen(viewOf(fresh.form, start));
      if (early) setNotice({ tone: "error", title: ["Check part", row.number].join(" "), text: early });
    } catch {
      if (at !== openRun.current) return;
      setOpening(null);
      setNotice({ tone: "error", title: ["Part", row.number, "did not open"].join(" "), text: "Its stock and its history did not load. Check the connection, then try again." });
    }
  };

  /** Open the editor of a new part. A part names the member who adds it, so with no email the app writes nothing. */
  const startNew = (edit: EditForm = newPart(), copied = false) => {
    if (!loaded || busy) return;
    turn();
    if (!myEmail) {
      setNotice({ tone: "error", title: "You cannot add a part here", text: NO_VIEWER });
      return;
    }
    setOpen({ mode: "edit", edit, before: edit, part: null, copied });
  };

  /**
   * Enter in the search box. A barcode scanner types the number and presses Enter, so text that is one part number
   * opens that part. When the list does not hold the number, the page asks the store, because the list has a limit.
   */
  const scan = async (text: string) => {
    const number = partNumber(text);
    if (!number) return;
    if (busy || working.current) {
      setNotice({ tone: "error", title: [number, "is not open"].join(" "), text: "Another change still waits. Scan the part again after it." });
      return;
    }
    const row = partWithNumber(rows, number);
    if (row) {
      setQ("");
      void openPart(row);
      return;
    }
    const at = turn();
    setOpening(number);
    try {
      const found = (await readByNumber(door, text))[0];
      if (at !== openRun.current) return;
      setOpening(null);
      if (found) {
        setQ("");
        void openPart(partRowOf(found));
      } else setMissed(number);
    } catch {
      if (at !== openRun.current) return;
      setOpening(null);
      setNotice({ tone: "error", title: [number, "could not be looked up"].join(" "), text: "Check the connection, then press Enter again." });
    }
  };
  const onSearchKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === "Enter" && !e.nativeEvent.isComposing && e.target instanceof HTMLInputElement) void scan(e.target.value);
  };

  /** Ask the page for one file. It goes to the part that was open at the click, and to no other part. */
  const pickFile = (field: PickField) => {
    if (!door.pickFile || picking || busy || open?.mode !== "edit" || (field === "files" && open.edit.files.length >= MAX_FILES)) return;
    pickRun.current += 1;
    const at = pickRun.current;
    setPicking(field);
    setPickError(null);
    // No wait before the door call: the click of the member must reach the page at once, so the picker opens.
    let asked: Promise<PickedFile | null>;
    try {
      asked = door.pickFile({ object: "part", field, accept: field === "photo" ? PHOTO_TYPES : FILE_TYPES });
    } catch (e) {
      asked = Promise.reject(e);
    }
    asked.then(
      (file) => {
        if (at !== pickRun.current) return;
        setPicking(null);
        if (!file) return;
        const item = { key: newKey(), id: file.id, name: file.name, mime: file.mime, size: file.size };
        setOpen((o) => (o?.mode !== "edit" ? o : { ...o, edit: field === "photo" ? { ...o.edit, photo: item } : { ...o.edit, files: [...o.edit.files, item] } }));
      },
      (e: unknown) => {
        if (at !== pickRun.current) return;
        setPicking(null);
        setPickError(e instanceof Error && e.message ? e.message : "The file did not upload. Try again.");
      },
    );
  };

  /** Read the next lines of a long history. A part that changed or closed in the meantime keeps its own lines. */
  const readOlder = async () => {
    if (open?.mode !== "view" || !part?.id || sample || loadingOlder || busy) return;
    const { id, moveCount } = part;
    const at = openRun.current;
    setLoadingOlder(true);
    try {
      const older = movesOf(await readMoves(door, id, part.moves.length));
      if (at !== openRun.current) return;
      setOpen((o) => {
        if (o?.mode !== "view" || o.form.id !== id || o.form.moveCount !== moveCount) return o;
        const held = new Set(o.form.moves.map((m) => m.id));
        const added = older.filter((m) => !held.has(m.id));
        const moves = [...o.form.moves, ...added];
        return { ...o, form: { ...o.form, moves }, end: !added.length || moves.length > MAX_OFFSET };
      });
    } catch {
      if (at === openRun.current) setNotice({ tone: "error", title: "The older changes did not load", text: "Check the connection, then try again." });
    } finally {
      if (at === openRun.current) setLoadingOlder(false);
    }
  };

  // ── the writes ─────────────────────────────────────────────────────────────
  /** True when the page still shows what the write `at` started from, or the page of the same part. */
  const stillOpen = (o: Open | null, id: string | null, at: number) => openRun.current === at || (!!id && o?.mode === "view" && o.form.id === id);

  /**
   * Show a part after the write `at`, or the list when it is gone. The member can go away while the card waits, and the
   * end of the write must not replace what is open then. A leave question of before is out of date. A write of the
   * reorder list starts with nothing open (`opened` false), so its end opens nothing.
   *
   * `keep`: the write did not go. An open editor then keeps its boxes, on the part as it is now.
   */
  const showAfter = (next: PartForm | null, id: string | null, at: number, opened: boolean, keep = false) => {
    if (openRun.current === at) setLeaving(null);
    if (!opened) return;
    setOpen((o) => (!stillOpen(o, id, at) ? o : !next ? null : keep && o?.mode === "edit" ? { ...o, part: next } : viewOf(next, o?.mode === "view" ? o.start : "out")));
  };

  /**
   * Read the part again just before a write, and after a write with no clear answer. When the part changed, write nothing:
   * show it as it is now, and say what happened. Answers true when the part is as the page read it. A new part needs no check.
   *
   * `state` is `before` for the check of a click, `unsure` after a lost answer, and `refused` when the store took another
   * change first. Only `unsure` can say that THIS change is stored. A line of an earlier click is named as the earlier one,
   * and what the member typed after it stays (`settle`).
   *
   * Each update also names `files`, so the platform refuses the write when the part changed before Approve
   * (`record_changed`). And each new line names its `slot`, so the store refuses the second of two changes that rest on
   * one stock.
   */
  const checkFresh = async (w: Write, at: number, state: "before" | "unsure" | "refused"): Promise<boolean> => {
    const { before, opened } = w;
    if (!before?.id) return true;
    const { id, number } = before;
    let read: Fresh | null = null;
    try {
      read = await readPart(door, id);
    } catch {
      setNotice(sent.current.has(id)
        ? { tone: "error", title: ["The change to part", number, "may be saved"].join(" "), text: READ_FAILED }
        : { tone: "error", title: ["Part", number, "could not be checked"].join(" "), text: "Nothing is saved. Check the connection, then try again." });
      return false;
    }
    if (!changedSince(before, read?.form ?? null)) return true;
    patch(id, read?.record ?? null);
    lost.current.delete(id);
    if (!read) {
      sent.current.delete(id);
      showAfter(null, id, at, opened);
      setNotice({ tone: "error", title: ["Part", number, "is not in the app any more"].join(" "), text: "Another member took it out. Nothing is saved." });
      return false;
    }
    const fresh = read.form;
    const stock = ["The stock is", quantityText(fresh.onHand, fresh.unit), "now."].join(" ");
    const ends = settle(id, fresh, state === "unsure" ? w.plan : null);
    const here = openRun.current === at;

    // The part holds this change already: the edit, the order or the line that this click sent.
    if (ends.own === "mine" || holdsPlan(fresh, w.plan)) {
      showAfter(fresh, id, at, opened);
      if (here) w.after?.();
      const early = earlyText(ends, fresh);
      setNotice(ends.own === "mine"
        ? { tone: "success", title: ["Your change to part", number, "is stored"].join(" "), text: ["The connection dropped during it.", stock].join(" ") }
        : { tone: early ? "error" : "success", title: ["Part", number, "holds your change now"].join(" "), text: [early, stock].filter(Boolean).join(" ") });
      return false;
    }

    // An edit writes the boxes only. So it stays open when no box moved, and one more press saves it.
    const editing = !!w.editor;
    const keep = editing && sameBoxes(before, fresh);
    showAfter(fresh, id, at, opened, keep);
    const again = ends.mine.some((one) => one.draft && w.draft && sameDraft(one.draft, w.draft));
    // The place is too old to read. The change can be stored, so its boxes start empty.
    const hidden = [...ends.unknown.map((one) => lineText(one.plan, fresh.unit)), ends.own === "unknown" ? lineText(w.plan, fresh.unit) : ""].find(Boolean);
    if (hidden && here) setBoxVersion((n) => n + 1);
    const kept = again ? "The boxes are empty now, so it does not go out twice."
      : hidden && w.draft ? ["The boxes are empty now. Look in the history for this change:", [hidden, "."].join("")].join(" ")
        : keep ? "Your edits are still here, and they are not saved yet. Save them again."
          : [typeof w.dropped === "string" ? w.dropped : w.dropped(fresh), ends.mine.length && w.draft ? "It is not saved, and it would be one more change." : ""].filter(Boolean).join(" ");
    const open = ends.own === "absent" || ends.absent.length > 0;
    const why = earlyText({ ...ends, other: w.draft ? [] : ends.other }, fresh)
      || (w.draft && (state === "refused" || ends.own === "other" || ends.other.length) ? "Another change of the stock came first. Your change is not saved."
        : open ? ["Somebody else changed this part, and the page does not find your", ends.own === "absent" ? "change yet." : ["earlier change yet: ", lineText(ends.absent[0].plan, fresh.unit), "."].join("")].join(" ")
          : ends.unknown.length || ends.own === "unknown" ? SHOWN_NOW
            : "Somebody else changed this part after you opened it. Nothing is saved.");
    setNotice({
      tone: "error",
      title: ends.own === "absent" ? [w.what, "may not be saved"].join(" ")
        // "Try again" would ask for a second use of a change that is stored.
        : ends.mine.length ? ["Check part", number].join(" ") : ["Part", number, "changed. Check it, then try again."].join(" "),
      text: [why, stock, kept, open && w.draft && !ends.mine.length ? LOOKS_FIRST : ""].filter(Boolean).join(" "),
    });
    return false;
  };

  interface Write {
    /** The part as the page read it, or null for a new one. */
    before: PartForm | null;
    plan: Plan;
    what: string;
    done: Notice;
    opened: boolean;
    /** The boxes of a change of the stock. */
    draft?: StockDraft;
    /** True for the write of the editor. */
    editor?: boolean;
    /** What a stale read keeps and drops, in words. */
    dropped: Dropped;
    /** A last check before the send. It answers false after it told the member why. */
    guard?: (key: string) => Promise<boolean>;
    /** True when the stored new part is as the form says. The look for a lost create cannot compare each field. */
    asTyped?: (stored: PartForm) => boolean;
    after?: () => void;
  }

  /** The one way of each write: check the part, send ONE write, read again, and say what happened. */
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
      // The end of this write is known. An earlier one can still be open.
      sent.current.set(key, (sent.current.get(key) ?? []).filter((one) => one.plan !== w.plan));
      if (!sent.current.get(key)?.length) sent.current.delete(key);
      if (!res.ok) {
        // The store took the change of another member first. Show the part as it is now.
        if (movedOn(res.message) && !(await checkFresh(w, at, "refused"))) return;
        setNotice(notSaved(res.message, w.what));
        return;
      }
      // The write landed. When the read after it fails, the page closes the part and says that it is saved, because what
      // it shows is out of date, and a second save of a new part would make it twice.
      const id = w.before?.id ?? createdId(res.data);
      const fresh = id ? await readPart(door, id).catch(() => null) : null;
      if (id && fresh) patch(id, fresh.record);
      else void load();
      if (openRun.current === at) {
        setTried(false);
        w.after?.();
      }
      showAfter(fresh?.form ?? null, id, at, w.opened);
      // An earlier use that landed late shows in this read. A change of the stock took its place, so there is no news then.
      const early = fresh && w.before ? earlyText(settle(key, fresh.form, null), fresh.form) : "";
      const done = early && !w.draft ? { tone: "error" as const, title: ["Check part", fresh?.form.number ?? ""].join(" "), text: [[w.done.title, "."].join(""), early].join(" ") } : w.done;
      const edited = res.edited || (res.edited === false && !!fresh && !!w.asTyped && !w.asTyped(fresh.form));
      setNotice(edited ? { tone: "error", title: ["Check part", fresh?.form.number ?? ""].join(" ").trim(), text: FIRST_SAVE_TEXT }
        : fresh ? done : { ...w.done, text: "It is saved, but the page could not read it again. Open it from the list to check it." });
    } catch {
      if (openRun.current === at) setLeaving(null);
      setNotice({ tone: "error", title: [w.what, "may not be saved"].join(" "), text: "The connection dropped. Open the part from the list to check, then try again." });
    } finally {
      working.current = false;
      setBusy(false);
    }
  };

  const author = (): Author => ({ name: me?.name || myEmail, email: myEmail, now: Date.now() });

  /** The part that holds the number of the editor already, or null. A create whose answer was lost can hold it itself. */
  const takenBy = (edit: EditForm) => (!edit.id && lost.current.has(["new", openRun.current].join("-")) ? null : partWithNumber(real, edit.number, edit.id));

  const save = () => {
    if (open?.mode !== "edit" || busy || picking || left <= 0) return;
    const { edit, part: before } = open;
    setTried(true);
    const count = Object.keys(editProblems(edit, before?.onHand ?? 0, takenBy(edit), before?.orderedQty)).length;
    const plan = savePlan(edit, author());
    if (!plan || count) {
      setNotice({ tone: "error", title: "The part is not saved yet", text: !plan ? NO_VIEWER : ["Fix", count === 1 ? "the field" : "the fields", "marked in red, then try again."].join(" ") });
      return;
    }
    const number = partNumber(edit.number);
    const what = ["Part", number].join(" ");
    const level = readQuantity(edit.reorderAt, edit.unit, true).value ?? null;
    void write({
      before, plan, what, opened: true, editor: true,
      done: { tone: "success", title: [what, "is saved"].join(" ") },
      dropped: "Your typed edits and the files that you added are not kept. Edit it again if it still needs your change.",
      asTyped: (stored) => stored.reorderAt === level,
      // The list can miss a part: it has a limit, and another member can add one. So ask the store too.
      guard: async (key) => {
        if ((before && partNumber(before.number) === number) || lost.current.has(key)) return true;
        let other: Row | undefined;
        try {
          other = (await readByNumber(door, edit.number)).find((r) => String(r.id) !== edit.id);
        } catch {
          setNotice({ tone: "error", title: ["The number", number, "could not be checked"].join(" "), text: "Nothing is saved. Check the connection, then try again." });
          return false;
        }
        if (!other) return true;
        patch(String(other.id), other);
        setNotice({ tone: "error", title: [what, "is not saved"].join(" "), text: takenText(String(other.name ?? "")) });
        return false;
      },
    });
  };

  /** One change of a saved part: the stock or the order. A sample changes on this page only. */
  const step = (w: { form: PartForm; plan: Plan | null; done: Notice; what: string; opened: boolean; dropped: Dropped; draft?: StockDraft; after: () => void }) => {
    if (busy || working.current) return;
    if (!myEmail) {
      setNotice({ tone: "error", title: "Nothing is saved", text: NO_VIEWER });
      return;
    }
    if (!w.plan) return;
    if (isSampleId(w.form.id)) {
      const next = afterPlan(w.form, w.plan);
      setSamples(sampleSet.map((f) => (f.id === next.id ? next : f)));
      if (w.opened) setOpen((o) => viewOf(next, o?.mode === "view" ? o.start : "out"));
      w.after();
      setNotice({ ...w.done, text: [w.done.text, "Nothing is saved, because this is a sample."].filter(Boolean).join(" ") });
      return;
    }
    if (left <= 0) return;
    void write({ before: w.form, plan: w.plan, what: w.what, done: w.done, opened: w.opened, dropped: w.dropped, draft: w.draft, after: w.after });
  };

  const onStock = (draft: StockDraft) => {
    if (!part) return;
    // The boxes start again after the write, with the same kind: a member who receives ten parts picks Receive once.
    setOpen((o) => (o?.mode === "view" ? { ...o, start: draft.kind } : o));
    const plan = stockPlan(part, draft, author());
    if (!plan) return step({ form: part, plan, done: { tone: "success", title: "" }, what: "", opened: true, dropped: "", after: () => undefined });
    const next = afterPlan(part, plan);
    const text = [
      isOnOrder(part) && !isOnOrder(next) ? "The order is closed." : "",
      isOnOrder(next) ? "" : isOut(next) ? "It is out now. Reorder it." : isLow(next) && !isLow(part) ? "It is low now. Reorder it." : "",
    ].filter(Boolean).join(" ");
    step({
      form: part, plan, opened: true, draft, what: ["The change to", part.number].join(" "),
      dropped: (fresh) => (drafts.order && isOnOrder(part) && !isOnOrder(fresh) ? "The stock boxes keep what you typed. The order is closed now, so its form is closed too." : KEPT),
      done: { tone: "success", title: stockDone(part, plan, draft.kind), text: text || undefined }, after: () => setBoxVersion((n) => n + 1),
    });
  };
  const orderDone = (form: PartForm, plan: Plan | null): Notice => ({
    tone: "success", title: ["Part", form.number, "is on order:", plan ? orderText(afterPlan(form, plan), today) : ""].join(" "), text: "The app sent nothing to the supplier.",
  });
  const onOrder = (draft: OrderDraft) => {
    if (!part) return;
    const plan = orderPlan(part, draft, today, author());
    step({ form: part, plan, opened: true, what: ["The order of", part.number].join(" "), done: orderDone(part, plan),
      // An order that closed takes its form with it.
      dropped: (fresh) => (isOnOrder(part) && !isOnOrder(fresh) ? "The order is closed now, so its form is closed too." : KEPT), after: () => setOrdering(false) });
  };
  const onCancelOrder = () => {
    if (!part) return;
    step({
      form: part, plan: cancelOrderPlan(part, author()), opened: true, dropped: "", what: ["The change to", part.number].join(" "),
      done: { tone: "success", title: ["The order of", part.number, "is off"].join(" "), text: "The app told the supplier nothing." }, after: () => setOrdering(false),
    });
  };
  /** "Mark as ordered" on the reorder list. The part does not open, so the member goes down the list. */
  const orderFromList = (row: PartRow, draft: OrderDraft) => {
    const record = (records ?? []).find((r) => String(r.id) === row.id);
    const form = isSampleId(row.id) ? sampleSet.find((f) => f.id === row.id) : record ? partFormOf(record, []) : undefined;
    if (!form) return;
    const plan = orderPlan(form, draft, today, author());
    step({ form, plan, opened: false, what: ["The order of", form.number].join(" "), done: orderDone(form, plan),
      // A part that leaves the list, or its supplier, takes its form with it.
      dropped: (fresh) => (!toReorder(fresh) ? [isOnOrder(fresh) ? "It is on order now" : "It needs no order now", ", so it left this list with what you typed."].join("")
        : fresh.supplier === form.supplier ? KEPT : "It moved to another supplier on this list, so enter the order again there."), after: () => setOrderFor(null) });
  };

  // ── the header of the app: the page, or what is open and its actions ────────
  const actions = !open ? (
    <Button variant="primary" size="sm" icon="Plus" disabled={busy || !loaded} onClick={() => leave(() => startNew())}>New part</Button>
  ) : open.mode === "edit" ? (
    <>
      <span role="status" className="hidden text-xs text-muted-foreground @[48rem]:inline">
        {slow ? "Approve the change in the card under the app" : picking ? "Waiting for the file" : dirty ? "Not saved yet" : ""}
      </span>
      <Button variant="primary" size="sm" icon="Check" loading={busy} disabled={busy || !!picking || left <= 0} onClick={save}>
        {open.part ? "Save changes" : "Add the part"}
      </Button>
    </>
  ) : sample ? (
    <Button variant="secondary" size="sm" icon="Plus" disabled={busy || !loaded} onClick={() => leave(() => startNew(copyOfSample(open.form), true))}>Add this part to my list</Button>
  ) : myEmail ? (
    <Button variant="secondary" size="sm" icon="Pencil" disabled={busy} onClick={() => leave(() => {
      const edit = editFormOf(open.form);
      setOpen({ mode: "edit", edit, before: edit, part: open.form, copied: false });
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

  const editing = open?.mode === "edit";
  const leavingView = leaving ? (
    <Alert icon="TriangleAlert">
      <div className="flex min-w-0 flex-1 flex-col gap-2 @[48rem]:flex-row @[48rem]:items-center @[48rem]:justify-between">
        <div className="min-w-0">
          <AlertTitle>{editing ? "Leave without saving?" : "Leave without saving what you typed?"}</AlertTitle>
          <AlertDescription>
            {editing ? "Your changes are not saved, and they are lost when you leave. So is a file that still uploads."
              : "The quantity and the words that you typed are not saved, and they are lost when you leave."}
          </AlertDescription>
        </div>
        <div className="flex shrink-0 flex-wrap gap-2">
          <Button variant="ghost" size="sm" onClick={() => setLeaving(null)}>{editing ? "Keep editing" : "Keep writing"}</Button>
          <Button variant="destructive" size="sm" onClick={() => { const then = leaving; setLeaving(null); then?.(); }}>Leave and lose the changes</Button>
        </div>
      </div>
    </Alert>
  ) : null;

  const cappedView = capped ? (
    <Alert icon="Info">
      <div className="min-w-0">
        <AlertTitle>Only the first 2,000 parts show</AlertTitle>
        <AlertDescription>The app holds more parts than one page reads. The counts, the value, the reorder list and the search cover these 2,000 only. To open any other part, enter its whole number in the search and press Enter.</AlertDescription>
      </div>
    </Alert>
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
              <AlertTitle>The parts did not load</AlertTitle>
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
              <AlertTitle>These are sample parts</AlertTitle>
              <AlertDescription>Open one to use, receive, count or order it. Nothing in a sample is saved. You can add a sample to your own list from its page, and your first part takes their place.</AlertDescription>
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
    <div className="flex flex-col gap-4" aria-busy="true" aria-label="Loading the parts">
      <p role="status" className="text-xs text-muted-foreground">Reading the records. New is off until they load.</p>
      <div className="grid grid-cols-2 gap-3 @[64rem]:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-20" />)}</div>
      <Skeleton className="h-9" />
      <Skeleton className="h-64" />
    </div>
  );

  const badges = (r: PartRow) => {
    const state = stockBadge(r);
    return (
      <>
        <Badge variant={state.badge}>{state.label}</Badge>
        {isLate(r, today) ? <Badge variant="destructive">Late</Badge> : isOnOrder(r) ? <Badge variant="default">On order</Badge> : null}
      </>
    );
  };
  const placeOf = (r: PartRow) => [r.bin ? ["Bin", r.bin].join(" ") : "", r.supplier].filter(Boolean).join(" · ");
  const sampleBadge = (r: PartRow) => (r.sample ? <Badge variant="outline">Sample</Badge> : null);

  /** The parts as a list on a phone, and as a table on a wide page. */
  const listOf = (list: PartRow[]) => (
    <>
      <div className="flex flex-col gap-2 @[64rem]:hidden">
        <ul className="flex flex-col divide-y divide-border rounded-xl border border-border bg-card" aria-label="Parts">
          {list.slice(0, phoneRows).map((r) => (
            <li key={r.id}>
              <button type="button" disabled={busy} onClick={() => void openPart(r)}
                className="flex w-full items-start justify-between gap-3 px-3 py-3 text-left hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring disabled:opacity-60">
                <span className="flex min-w-0 flex-col gap-0.5">
                  <span className="break-words text-sm font-medium text-foreground">{r.name || "No name yet"}</span>
                  <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">{r.number}{sampleBadge(r)}</span>
                  <span className="text-xs text-muted-foreground">{placeOf(r) || "No bin and no supplier"}</span>
                  {isOnOrder(r) ? <span className={isLate(r, today) ? "text-xs font-medium text-destructive" : "text-xs text-muted-foreground"}>{["On order:", orderText(r, today)].join(" ")}</span> : null}
                </span>
                <span className="flex shrink-0 flex-col items-end gap-1">
                  <span className="text-sm font-semibold tabular-nums text-foreground">{quantityText(r.onHand, r.unit)}</span>
                  {badges(r)}
                </span>
              </button>
            </li>
          ))}
        </ul>
        {list.length > phoneRows ? (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-xs text-muted-foreground">{["The first", numberText(phoneRows), "of", numberText(list.length), "parts show. Search to find the others."].join(" ")}</p>
            <Button variant="secondary" size="sm" onClick={() => setPhoneRows((n) => n + PHONE_ROWS)}>Show more parts</Button>
          </div>
        ) : null}
      </div>
      <div className="hidden @[64rem]:block">
        <DataTable
          pageSize={25}
          filterable={false}
          onRowClick={busy ? undefined : (row) => void openPart(row as unknown as PartRow)}
          columns={[
            {
              key: "name", header: "Part", minWidth: "16rem",
              cell: ({ row }: { row: PartRow }) => (
                <span className="flex min-w-0 flex-col gap-0.5">
                  {/* The name is the keyboard way into the row: the click of a table row reaches no key. */}
                  <button type="button" disabled={busy} onClick={(e) => { e.stopPropagation(); void openPart(row); }}
                    className="rounded-sm text-left font-medium text-foreground hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60">
                    {row.name || "No name yet"}
                  </button>
                  <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">{row.number}{sampleBadge(row)}</span>
                </span>
              ),
            },
            { key: "bin", header: "Bin", nowrap: true, cell: ({ row }: { row: PartRow }) => <span className={row.bin ? "text-foreground" : "text-muted-foreground"}>{row.bin || "No bin"}</span> },
            { key: "supplier", header: "Supplier", cell: ({ row }: { row: PartRow }) => <span className={row.supplier ? "text-foreground" : "text-muted-foreground"}>{row.supplier || "No supplier"}</span> },
            {
              key: "onHand", header: "Stock", nowrap: true, align: "right",
              cell: ({ row }: { row: PartRow }) => <span className="font-medium tabular-nums text-foreground">{quantityText(row.onHand, row.unit)}</span>,
            },
            {
              key: "expectedOn", header: "Order", cell: ({ row }: { row: PartRow }) => (
                <span className={isLate(row, today) ? "font-medium text-destructive" : isOnOrder(row) ? "text-foreground" : "text-muted-foreground"}>{orderText(row, today) || "None"}</span>
              ),
            },
            { key: "state", header: "State", nowrap: true, sortable: false, cell: ({ row }: { row: PartRow }) => <span className="inline-flex items-center gap-1">{badges(row)}</span> },
          ]}
          data={list as unknown as Row[]}
        />
      </div>
    </>
  );

  const tiles = (
    <div className="grid grid-cols-2 gap-3 @[64rem]:grid-cols-4">
      <StatTile label="Parts" icon="Boxes" value={summary.all} hint={capped ? "The first 2,000 only" : "In the list"} />
      <StatTile label="Low or out" icon="TriangleAlert" value={summary.lowOrOut} hint={summary.reorder ? [summary.reorder, "to order"].join(" ") : "Nothing to order"} />
      <StatTile label="On order" icon="ShoppingCart" value={summary.onOrder} hint={summary.late ? [summary.late, summary.late === 1 ? "is late" : "are late"].join(" ") : "Nothing is late"} />
      <StatTile label="Value of the stock" icon="IndianRupee" value={rupees(summary.value)} className="break-words"
        hint={summary.noCost ? [summary.noCost, summary.noCost === 1 ? "part has no cost" : "parts have no cost"].join(" ") : "At the cost of each part"} />
    </div>
  );

  const chips: readonly { id: Show; label: string; count: number }[] = [
    { id: "all", label: "All", count: summary.all }, { id: "low", label: "Low", count: summary.low },
    { id: "out", label: "Out", count: summary.out }, { id: "order", label: "On order", count: summary.onOrder },
  ];
  const filterBar = (
    <div ref={listBox} onKeyDown={onSearchKey}>
      <FilterBar
        search={q}
        onSearchChange={(text) => { setQ(text); setMissed(null); setPhoneRows(PHONE_ROWS); }}
        searchPlaceholder="Search or scan a part"
        filters={chips.map((c) => ({ id: c.id, label: c.label, count: c.count, active: show === c.id }))}
        onFilterToggle={(id) => { setShow(id as Show); setPhoneRows(PHONE_ROWS); }}
        sort={{ options: [{ id: "number", label: "Number" }, { id: "name", label: "Name" }, { id: "action", label: "Needs action first" }], value: sort, onChange: setSort }}
      />
    </div>
  );
  const missedView = missed ? (
    <Alert icon="SearchX">
      <div className="flex min-w-0 flex-1 flex-col gap-2 @[48rem]:flex-row @[48rem]:items-center @[48rem]:justify-between">
        <div className="min-w-0">
          <AlertTitle className="break-words">{["No part has the number", missed].join(" ")}</AlertTitle>
          <AlertDescription>Check the number, or add a part with it.</AlertDescription>
        </div>
        <div className="flex shrink-0 gap-2">
          <Button variant="primary" size="sm" icon="Plus" disabled={busy || !loaded} onClick={() => { setQ(""); startNew(newPart(missed)); }}>Add this part</Button>
        </div>
      </div>
    </Alert>
  ) : null;

  const samplesButton = !real.length && samplesHidden ? <Button variant="ghost" size="sm" onClick={() => setSamplesHidden(false)}>Show the samples</Button> : null;
  const partsPage = rows.length ? (
    <>
      {tiles}
      {filterBar}
      {missedView}
      {shown.length ? listOf(shown) : missed ? null : (
        <EmptyState icon="SearchX" title="No part matches" description="Change the search or the filter. To add a part with this number, press Enter in the search."
          action={<Button variant="secondary" size="sm" onClick={() => { setQ(""); setShow("all"); }}>Clear the search and the filter</Button>} />
      )}
    </>
  ) : failed ? null : (
    <EmptyState icon="Boxes" title="No parts yet"
      description="Add each part with its number, its bin and its stock. Then receive, use and count it here, and the app says what to order."
      action={(
        <div className="flex flex-wrap justify-center gap-2">
          {samplesButton}
          <Button variant="primary" size="sm" icon="Plus" disabled={busy || !loaded} onClick={() => startNew()}>New part</Button>
        </div>
      )} />
  );

  const nameButton = (r: PartRow, start: MoveKind = "out") => (
    <button type="button" disabled={busy} onClick={() => leave(() => void openPart(r, start))}
      className="rounded-sm text-left text-sm font-medium text-foreground hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60">
      {r.name || "No name yet"}
    </button>
  );
  const total = groups.reduce((sum, g) => sum + g.cost, 0);
  const noCostText = (n: number) => (n ? [n, n === 1 ? "part has no cost, so it is not in the sum." : "parts have no cost, so they are not in the sum."].join(" ") : "");
  const reorderPage = (
    <>
      {groups.length ? (
        <p className="text-sm text-foreground">
          {[summary.reorder, summary.reorder === 1 ? "part needs an order, for" : "parts need an order, for", [rupees(total), " in all."].join(""), noCostText(groups.reduce((n, g) => n + g.noCost, 0))].filter(Boolean).join(" ")}
        </p>
      ) : failed ? null : (
        <EmptyState icon="CircleCheck" title="Nothing to order" description="A part shows here when its stock is 0, or at or under its reorder level, and nothing is on order."
          action={rows.length ? undefined : samplesButton ?? undefined} />
      )}
      {groups.length && !myEmail ? (
        <p className="flex items-start gap-2 text-sm text-muted-foreground">
          <Icon name="Lock" size={14} className="mt-0.5 shrink-0" />
          <span>{["Mark as ordered is off.", NO_VIEWER].join(" ")}</span>
        </p>
      ) : null}
      {groups.map((g) => (
        <Card key={g.supplier || "none"} role="region" aria-label={g.supplier || "No supplier"}>
          <CardHeader>
            <div className="flex flex-wrap items-start justify-between gap-2">
              <CardTitle className="min-w-0 break-words">{g.supplier || "No supplier"}</CardTitle>
              <span className="text-sm font-medium tabular-nums text-foreground">{g.noCost === g.parts.length ? "No cost" : rupees(g.cost)}</span>
            </div>
            <CardDescription>
              {[g.parts.length, g.parts.length === 1 ? "part to order." : "parts to order.", g.supplier ? "" : "Add a supplier to a part, so the list groups it.", noCostText(g.noCost)].filter(Boolean).join(" ")}
            </CardDescription>
          </CardHeader>
          <CardContent>
            <ul className="flex flex-col divide-y divide-border">
              {g.parts.map(({ part: r, quantity, cost }) => (
                <li key={r.id} className="@container flex flex-col gap-3 py-3">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <span className="flex min-w-0 flex-1 basis-48 flex-col gap-0.5">
                      {nameButton(r)}
                      <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">{[r.number, r.bin ? ["Bin", r.bin].join(" ") : ""].filter(Boolean).join(" · ")}{badges(r)}{sampleBadge(r)}</span>
                      <span className="text-xs text-muted-foreground">
                        {[["Stock", quantityText(r.onHand, r.unit)].join(" "), r.reorderAt === null ? "no reorder level" : ["reorder at", numberText(r.reorderAt)].join(" ")].join(", ")}
                      </span>
                    </span>
                    <span className="flex shrink-0 items-center gap-4">
                      <span className="flex flex-col items-end gap-0.5">
                        <span className="text-sm font-medium tabular-nums text-foreground">{["Order", quantityText(quantity, r.unit)].join(" ")}</span>
                        <span className="text-xs tabular-nums text-muted-foreground">{cost === null ? "No cost" : rupees(cost)}</span>
                      </span>
                      {orderFor === r.id ? null : (
                        <Button variant="secondary" size="sm" disabled={busy || (!r.sample && left <= 0) || !myEmail} aria-label={["Mark", r.number, "as ordered"].join(" ")}
                          onClick={() => leave(() => setOrderFor(r.id))}>Mark as ordered</Button>
                      )}
                    </span>
                  </div>
                  {orderFor === r.id ? (
                    <div className="rounded-lg border border-border bg-muted/40 p-3">
                      <OrderForm id={["r", r.id].join("-")} part={r} today={today} busy={busy} canWrite={!!r.sample || left > 0} onSave={(draft) => orderFromList(r, draft)}
                        onClose={() => setOrderFor(null)} onDraft={onListDraft} />
                    </div>
                  ) : null}
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      ))}
      {waiting.length ? (
        <Card role="region" aria-label="On order">
          <CardHeader>
            <CardTitle>On order</CardTitle>
            <CardDescription>{[waiting.length === 1 ? "1 part is on its way" : [waiting.length, "parts are on their way"].join(" "), summary.late ? [", ", summary.late, " late. Call the supplier."].join("") : "."].join("")}</CardDescription>
          </CardHeader>
          <CardContent>
            <ul className="flex flex-col divide-y divide-border">
              {waiting.map((r) => (
                <li key={r.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                  <span className="flex min-w-0 flex-1 basis-48 flex-col gap-0.5">
                    {nameButton(r, "in")}
                    <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">{[r.number, r.supplier].filter(Boolean).join(" · ")}{sampleBadge(r)}</span>
                    <span className={isLate(r, today) ? "text-xs font-medium text-destructive" : "text-xs text-muted-foreground"}>{orderText(r, today)}</span>
                  </span>
                  <Button variant="secondary" size="sm" disabled={busy} aria-label={["Receive", r.number].join(" ")} onClick={() => leave(() => void openPart(r, "in"))}>Receive</Button>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      ) : null}
    </>
  );

  const listPage = records === null ? loading : (
    <div className="flex flex-col gap-4">
      {head}
      {page === "reorder" ? reorderPage : partsPage}
    </div>
  );

  const backLabel = page === "reorder" ? "Reorder" : "All parts";
  const detailPage = open ? (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Button variant="ghost" size="sm" icon="ArrowLeft"
          onClick={() => leave(() => (open.mode === "edit" && open.part ? setOpen(viewOf(open.part)) : toList()))}>
          {open.mode === "edit" && open.part ? "Back to the part" : backLabel}
        </Button>
        <span className={editing ? "text-xs text-muted-foreground @[48rem]:hidden" : "text-xs text-muted-foreground"} role="status">
          {slow ? "Approve the change in the card under the app" : ""}
        </span>
      </div>
      {leavingView}
      {budgetView}
      {noticeView}
      {open.mode === "edit" ? (
        <PartEditor form={open.edit} copied={open.copied} onHand={open.part?.onHand ?? 0} savedUnit={open.part?.unit ?? open.edit.unit}
          problems={tried ? editProblems(open.edit, open.part?.onHand ?? 0, takenBy(open.edit), open.part?.orderedQty) : {}} busy={busy}
          door={door} picking={picking} pickError={pickError} onPick={pickFile} onSkipPick={dropPick}
          onChange={(change) => setOpen((o) => (o?.mode === "edit" ? { ...o, edit: change(o.edit) } : o))} />
      ) : (
        <PartView key={open.form.id} form={open.form} sample={sample} today={today} door={door} busy={busy} canWrite={sample || left > 0} block={myEmail ? null : NO_VIEWER}
          start={open.start} version={boxVersion} stored={stored} ordering={ordering} onOrdering={setOrdering} onStock={onStock} onOrder={onOrder} onCancelOrder={onCancelOrder}
          onOlder={open.end ? undefined : () => void readOlder()} loadingOlder={loadingOlder} onDraft={onDraft} />
      )}
    </div>
  ) : null;

  const openTitle = !open ? undefined : open.mode === "edit" ? (open.part ? open.part.number : "New part") : [open.form.number, sample ? "(sample)" : ""].filter(Boolean).join(" ");

  return (
    <AppShell
      title="Spares"
      nav={[
        { id: "parts", label: "Parts", icon: "Boxes", meta: summary.all ? String(summary.all) : undefined },
        { id: "reorder", label: "Reorder", icon: "ShoppingCart", meta: summary.reorder ? String(summary.reorder) : undefined },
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
