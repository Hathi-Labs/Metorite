import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  Alert, AlertDescription, AlertTitle, AppShell, Badge, Button, DataTable, EmptyState, FilterBar, Skeleton, StatTile, useChangesLeft, useMe,
} from "@cc/ui/blocks";
import type { Row, StudioDataDoor } from "@cc/ui/blocks";

import {
  NO_VIEWER, changedSince, createdId, formProblems, isMine, newTicket, nextPlace, ownSince, ownerChoices, ownerPlan, placeTaken,
  priorityPlan, replyPlan, repliesOf, savePlan, settleReplies, statusAfter, statusPlan, ticketFormOf, ticketRowOf, viewerEmail,
  type FileItem, type Person, type Plan, type TicketForm, type TicketRow,
} from "./data";
import { FIRST_SAVE_TEXT, READ_FAILED, STORED_NOW, sendOnce, type LostWrites } from "./lost";
import { TicketEditor, plural } from "./editor";
import {
  PRIORITIES, STATUSES, channelLabel, dueText, isOpenWork, isOverdue, isoTime, priorityOf, queueOrder, statusOf, summaryOf, timeOf,
  type Priority, type ReplyKind, type TicketStatus,
} from "./desk";
import { copyOfSample, isSampleId, sampleForms, sampleRows } from "./samples";
import { TicketView } from "./view";

/** The most pages that one read takes: 20 pages of 100 rows. */
const MAX_PAGES = 20;
/** The most rows that one read shows. */
export const MAX_ROWS = MAX_PAGES * 100;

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

async function readAll(door: StudioDataDoor, action: string, args: Record<string, unknown> = {}): Promise<Row[]> {
  return (await readPages(door, action, args)).rows;
}

/** The replies of one saved ticket, in their order. */
async function readTicket(door: StudioDataDoor, record: Record<string, unknown>): Promise<TicketForm> {
  const filter = [{ field: "ticket", op: "eq", value: String(record.id) }];
  const replies = await readAll(door, "object:ticket_reply.list", { filter });
  return ticketFormOf(record, repliesOf(replies as Record<string, unknown>[]));
}

/**
 * What is open: one ticket, in the editor or on its page. `v` changes at each fresh read, so the editor starts again.
 * `r` changes only after a new entry and after a stale read, so the reply box keeps its text across a change of the
 * owner, the priority or the status. `copied` marks a new ticket that copies a sample.
 */
type Open = { mode: "edit" | "view"; form: TicketForm; before?: TicketForm; v: number; r: number; copied?: boolean };

/** The result of the last action, shown at the top of the page. A screen sits in a frame as tall as its content, so a
 * toast or a dialog of the frame can draw out of sight: each result and each question stays in the page. */
type Notice = { tone: "success" | "error"; title: string; text?: string };

/** The words of a write that did not land, with the next step. */
function notSaved(message: string | undefined, what: string): Notice {
  if (/declined/i.test(message ?? "")) {
    return { tone: "error", title: [what, "is not saved"].join(" "), text: "You declined the change. Do it again when you are ready." };
  }
  if (/changed after the card/i.test(message ?? "")) {
    return { tone: "error", title: [what, "is not saved"].join(" "), text: "The ticket changed before you approved the card, so nothing is written. Check the ticket, then try again." };
  }
  return { tone: "error", title: [what, "is not saved"].join(" "), text: [message ?? "The change did not go through.", "Try again."].join(" ") };
}

const same = (a?: TicketForm, b?: TicketForm) => JSON.stringify(a) === JSON.stringify(b);

/** The words of a stale read on the page of a ticket: the reply box starts empty again. */
const TYPED_LOST = "Any text that you typed in the reply box is not kept, and the files that you attached are not added. Write it again if it is still needed.";
/** The words of another change that found the lost reply stored. */
const lateReplyText = (number: string) => ["Your earlier reply or note on ticket", number, "is stored too, so the reply box of that ticket is empty now. Text and files that you added after it are not kept."].join(" ");
/** The words when an entry of this member is new on the ticket, and this page did not send it. */
const ownText = (number: string) => ["A new reply or note of yours is on ticket", number, "now. Look at it first, so you do not add the same text twice."].join(" ");
/** The status filter of the queue: each status, or the work that is open, or all. */
const OPEN_WORK = "active";
const ANY = "all";

export default function Screen({ door }: { door: StudioDataDoor }) {
  const me = useMe();
  const myEmail = viewerEmail(me);
  const [now, setNow] = useState(() => Date.now());

  const [records, setRecords] = useState<Row[] | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [page, setPage] = useState("queue");
  const [open, setOpen] = useState<Open | null>(null);
  const [tried, setTried] = useState(false);
  const [busy, setBusy] = useState(false);
  const [samplesHidden, setSamplesHidden] = useState(false);
  const [samples, setSamples] = useState<TicketForm[] | null>(null);
  const [leaving, setLeaving] = useState<null | (() => void)>(null);
  // True while the reply box holds typed text or an attached file that is not added yet.
  const [drafting, setDrafting] = useState(false);
  // The number of the last open. A record that loads after the member went on has an older number, and it does not open.
  const openRun = useRef(0);
  // True when the store holds more tickets than one read takes.
  const [capped, setCapped] = useState(false);
  const [notice, setNotice] = useState<Notice | null>(null);
  // The page counts the changes, and the app only asks. `slow` is true while an approval card waits.
  const { left, card: slow } = useChangesLeft(door, busy);
  // The writes whose answer was lost. The next save of the same form looks for its own before it sends anything (`lost.ts`).
  const lost = useRef<LostWrites>(new Map());
  // The replies of each ticket whose answer was lost, each try of them. One can land during another change of the ticket.
  const lateReplies = useRef<Map<string, Plan[]>>(new Map());
  /** Sort them by a fresh read of the ticket. Answers true when one of them is stored. */
  const settleLate = (id: string, form: TicketForm): boolean => {
    const { landed, left: open } = settleReplies(form, lateReplies.current.get(id) ?? []);
    if (open.length) lateReplies.current.set(id, open);
    else lateReplies.current.delete(id);
    return landed;
  };
  const run = (plan: Plan, at: number) => sendOnce(door, lost.current, String(plan.args.id ?? `new-${at}`), plan, ["number", "customer", "subject", "opened_by_email"], (records ?? []).map((r) => String(r.id)));
  const [q, setQ] = useState("");
  const [status, setStatus] = useState(OPEN_WORK);
  const [priority, setPriority] = useState(ANY);
  const [unowned, setUnowned] = useState(false);
  const [sort, setSort] = useState("due");

  // The clock of "overdue" and "due in": it moves each minute, so a page that stays open stays right.
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 60_000);
    return () => clearInterval(t);
  }, []);

  const load = useCallback(async () => {
    try {
      const { rows: tickets, more } = await readPages(door, "object:ticket.list");
      setCapped(more);
      setRecords(tickets);
      setFailed(null);
      return tickets;
    } catch (e) {
      setFailed(e instanceof Error && e.message ? e.message : "The tickets did not load.");
      setRecords((r) => r ?? []);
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
  const real = useMemo(() => (records ?? []).map((r) => ticketRowOf(r as Record<string, unknown>)), [records]);
  const showSamples = records !== null && !failed && real.length === 0 && !samplesHidden;
  const sampleSet = useMemo(() => samples ?? sampleForms(now, me), [samples, now, me]);
  const rows = useMemo(() => (showSamples ? sampleRows(sampleSet) : real), [showSamples, sampleSet, real]);
  // The owner box offers real members only: the viewer and the owners of real tickets, never a made-up sample person.
  const choices = useMemo(() => ownerChoices(real, me), [real, me]);

  // "Mine" fails closed: with no email, the page cannot tell which ticket is the viewer's, so it shows none.
  const mine = useMemo(() => rows.filter((r) => isOpenWork(r.status) && isMine(r, me)), [rows, me]);
  const overdue = useMemo(() => rows.filter((r) => isOverdue(r, now)), [rows, now]);
  const openWork = useMemo(() => rows.filter((r) => isOpenWork(r.status)), [rows]);
  const summary = summaryOf(rows, now);

  const matches = useCallback((r: TicketRow) => {
    const text = q.trim().toLowerCase();
    return !text || [r.number, r.subject, r.customer, r.contactEmail, r.ownerName, r.owner].join(" ").toLowerCase().includes(text);
  }, [q]);
  const base = page === "mine" ? rows.filter((r) => isMine(r, me)) : page === "overdue" ? overdue : rows;
  const shown = useMemo(() => {
    const list = base.filter((r) =>
      (status === ANY || (status === OPEN_WORK ? isOpenWork(r.status) : r.status === status))
      && (priority === ANY || r.priority === priority)
      && (!unowned || !r.owner)
      && matches(r));
    return [...list].sort((a, b) =>
      sort === "newest" ? (timeOf(b.openedAt) ?? 0) - (timeOf(a.openedAt) ?? 0) || b.number.localeCompare(a.number)
        : sort === "priority" ? priorityOf(a.priority).rank - priorityOf(b.priority).rank || queueOrder(a, b)
          : queueOrder(a, b));
  }, [base, status, priority, unowned, sort, matches]);
  const filtered = !!q.trim() || status !== OPEN_WORK || priority !== ANY || unowned;
  const clearFilters = () => { setQ(""); setStatus(OPEN_WORK); setPriority(ANY); setUnowned(false); };

  // ── open, save, change and leave ───────────────────────────────────────────
  const show = (form: TicketForm, reset: boolean) =>
    setOpen((o) => ({ mode: "view", form, before: form, v: (o?.v ?? 0) + 1, r: (o?.r ?? 0) + (reset ? 1 : 0) }));

  const openTicket = async (row: TicketRow) => {
    openRun.current += 1;
    const run = openRun.current;
    setTried(false);
    setNotice(null);
    if (isSampleId(row.id)) {
      const form = sampleSet.find((f) => f.id === row.id);
      if (form) show(form, true);
      return;
    }
    const record = (records ?? []).find((r) => String(r.id) === row.id) as Record<string, unknown> | undefined;
    if (!record) return;
    try {
      const form = await readTicket(door, record);
      if (run !== openRun.current) return;
      if (!failed) lost.current.delete(row.id);
      // A try that this read does not hold can still land, and the member can type its text again.
      settleLate(row.id, form);
      show(form, true);
    } catch {
      if (run !== openRun.current) return;
      setNotice({ tone: "error", title: "The ticket did not open", text: "Its replies did not load. Check the connection, then try again." });
    }
  };

  const startNew = () => {
    openRun.current += 1;
    setTried(false);
    // A ticket names the member who opened it. With no email, the screen writes nothing.
    if (!myEmail) {
      setNotice({ tone: "error", title: "You cannot log a ticket here", text: NO_VIEWER });
      return;
    }
    setNotice(null);
    const form = newTicket(real.map((r) => r.number), Date.now(), me);
    setOpen((o) => ({ mode: "edit", form, before: form, v: (o?.v ?? 0) + 1, r: o?.r ?? 0 }));
  };

  /**
   * A new ticket of the member that copies a sample: the subject, the channel and the priority. It takes no customer,
   * contact, person or reply of the sample, because those are made up (`copyOfSample`).
   */
  const copySample = (form: TicketForm) => {
    if (!myEmail) {
      setNotice({ tone: "error", title: "You cannot log a ticket here", text: NO_VIEWER });
      return;
    }
    setTried(false);
    setNotice(null);
    const copy = copyOfSample(form, real.map((r) => r.number), Date.now(), me);
    setOpen((o) => ({ mode: "edit", form: copy, before: copy, v: (o?.v ?? 0) + 1, r: o?.r ?? 0, copied: true }));
  };

  const dirty = !!open && open.mode === "edit" && !same(open.form, open.before);
  const sample = !!open && isSampleId(open.form.id);
  const problems = open && tried ? formProblems(open.form) : {};

  /** Leave the open ticket. A change that is not saved asks first. */
  const leave = (then: () => void) => {
    const go = () => { openRun.current += 1; then(); };
    if ((dirty && !sample) || (drafting && open?.mode === "view")) setLeaving(() => go);
    else go();
  };

  /**
   * True when the page still shows what the write `at` started from, or the page of the same record. The member can open
   * another one while the card waits, and the end of the write must not replace it.
   */
  const stillOpen = (o: Open | null, id: string | null, at: number) => openRun.current === at || (!!id && o?.mode === "view" && o.form.id === id);

  /** Show the ticket `id` after the write `at`, or the list when it is gone. A leave question of before is out of date. */
  const showAfter = (form: TicketForm | null, id: string | null, at: number, reset: boolean) => {
    if (openRun.current === at) setLeaving(null);
    setOpen((o) => (!stillOpen(o, id, at) ? o
      : form ? { mode: "view", form, before: form, v: (o?.v ?? 0) + 1, r: (o?.r ?? 0) + (reset ? 1 : 0) } : null));
  };

  /**
   * Read the list and the ticket `id` again after a write, and show the ticket. `reset` empties the reply box. Answers
   * `landed` when a reply whose answer was lost is stored now: the box is emptied too, so the reply does not go out
   * twice. `own` when another new entry of this member is on it: the box keeps its text, and the words say so. It throws when the read fails, and then the page stays as it is.
   */
  const reopen = async (id: string | null, reset: boolean, at: number): Promise<"landed" | "own" | null> => {
    const fresh = await load();
    if (!fresh) throw new Error("The tickets did not load.");
    const record = id ? fresh.find((r) => String(r.id) === id) as Record<string, unknown> | undefined : undefined;
    const form = record ? await readTicket(door, record) : null;
    const landed = !!id && !!form && settleLate(id, form) && !reset;
    setSamplesHidden(false);
    showAfter(form, id, at, reset || landed);
    return landed ? "landed" : !reset && form && open?.before && ownSince(open.before, form, myEmail) ? "own" : null;
  };

  /**
   * Read the ticket again just before a write, and compare it with the read of the page. When any field changed (the
   * head, the owner, the priority, the status, a reply or a file), write nothing: show the ticket as it is now, and
   * say so. The words name nobody: it can be an earlier save of this member that landed late. Answers true when the
   * write may go. A new ticket needs no check.
   *
   * Each update also names `files`, so the platform keeps the time of the ticket that its card read, and refuses
   * the write when the ticket changed before Approve (`record_changed`).
   */
  const checkFresh = async (typed: string, at: number): Promise<boolean> => {
    if (!open?.form.id || !open.before) return true;
    const unread: Notice = lost.current.has(open.form.id)
      ? { tone: "error", title: ["The change to ticket", open.form.number, "may be saved"].join(" "), text: READ_FAILED }
      : { tone: "error", title: "The ticket could not be checked", text: "Nothing is saved. Check the connection, then try again." };
    const fresh = await load();
    if (!fresh) {
      setNotice(unread);
      return false;
    }
    const record = fresh.find((r) => String(r.id) === open.form.id) as Record<string, unknown> | undefined;
    let current: TicketForm | null = null;
    try {
      current = record ? await readTicket(door, record) : null;
    } catch {
      setNotice(unread);
      return false;
    }
    if (changedSince(open.before, current)) {
      showAfter(current, open.form.id, at, true);
      const landed = !!current && settleLate(open.form.id, current);
      if (current && (landed || lost.current.has(open.form.id))) {
        lost.current.delete(open.form.id);
        setNotice({ tone: "error", title: ["Check ticket", open.form.number].join(" "), text: STORED_NOW });
        return false;
      }
      setNotice({ tone: "error", title: ["Ticket", open.form.number, "changed. Check it, then try again."].join(" "),
        text: ["It changed after you opened it. Nothing is saved.", current && ownSince(open.before, current, myEmail) ? ownText(open.form.number) : "", typed].filter(Boolean).join(" ") });
      return false;
    }
    return true;
  };

  const save = async () => {
    if (!open || busy || left <= 0) return;
    if (!myEmail) {
      setNotice({ tone: "error", title: "The ticket is not saved", text: NO_VIEWER });
      return;
    }
    setTried(true);
    const form = open.form;
    const found = formProblems(form);
    if (Object.keys(found).length) {
      setNotice({ tone: "error", title: "The ticket is not saved yet", text: ["Fix", Object.keys(found).length === 1 ? "the field" : "the fields", "marked in red, then try again."].join(" ") });
      return;
    }
    const plan = savePlan(form, Date.now());
    const at = openRun.current;
    setLeaving(null);
    setBusy(true);
    setNotice(null);
    let stored = false;
    let edited = false;
    try {
      if (!(await checkFresh("Your typed edits are not kept. Edit it again if it still needs your change.", at))) return;
      // One write: the ticket. On the live app it is one approval.
      const res = await run(plan, at);
      if (res.unsure) {
        if (await checkFresh("", at)) setNotice({ tone: "error", title: ["Ticket", form.number, "may not be saved"].join(" "), text: res.message });
        void load();
        return;
      }
      if (!res.ok) {
        setNotice(notSaved(res.message, ["Ticket", form.number].join(" ")));
        return;
      }
      stored = true;
      edited = !!res.edited;
      await reopen(form.id ?? createdId(res.data), true, at);
      setTried(false);
      setNotice(edited ? { tone: "error", title: "Check the ticket", text: FIRST_SAVE_TEXT }
        : { tone: "success", title: ["Ticket", form.number, "is saved"].join(" ") });
    } catch {
      if (openRun.current === at) setLeaving(null);
      if (stored) {
        // The write landed, and only the read after it failed. The editor closes, because a second save would log it twice.
        setOpen((o) => (openRun.current === at ? null : o));
        setNotice(edited ? { tone: "error", title: "Check the ticket", text: FIRST_SAVE_TEXT }
          : { tone: "success", title: ["Ticket", form.number, "is saved"].join(" "), text: "The page could not read it again. Open it from the queue to check it." });
      } else setNotice({ tone: "error", title: ["Ticket", form.number, "may not be saved"].join(" "), text: "The connection dropped. Open the queue to check, then try again." });
    } finally {
      setBusy(false);
    }
  };

  /** One change of a saved ticket: the owner, the priority, the status, or a new entry. A sample changes on this page only. */
  const change = async (next: TicketForm, plan: Plan | null, done: Notice, entry: boolean) => {
    if (!open || busy) return;
    if (sample) {
      setSamples(sampleSet.map((f) => (f.id === next.id ? next : f)));
      show(next, entry);
      setNotice({ ...done, text: [done.text, "Nothing is saved, because this is a sample ticket."].filter(Boolean).join(" ") });
      return;
    }
    if (!myEmail) {
      setNotice({ tone: "error", title: "Nothing is saved", text: NO_VIEWER });
      return;
    }
    if (!plan || left <= 0) return;
    const at = openRun.current;
    setLeaving(null);
    setBusy(true);
    setNotice(null);
    let stored = false;
    try {
      if (!(await checkFresh(TYPED_LOST, at))) return;
      const res = await run(plan, at);
      if (res.unsure) {
        if (entry && next.id) lateReplies.current.set(next.id, [...(lateReplies.current.get(next.id) ?? []), plan]);
        if (await checkFresh("", at)) setNotice({ tone: "error", title: "The change may not be saved", text: res.message });
        void load();
        return;
      }
      if (!res.ok) {
        // The place of the reply is taken: by the first try of this reply, or by an entry of another member.
        if (entry && placeTaken(res.message) && !(await checkFresh(TYPED_LOST, at))) return;
        // The ticket changed under the card, and a lost reply can be that change. Only a read that holds it empties the box.
        if (next.id && lateReplies.current.has(next.id) && /changed after the card/i.test(res.message ?? "")
          && (await reopen(next.id, false, at).catch(() => null)) === "landed") {
          lost.current.delete(next.id);
          setNotice({ tone: "error", title: "The change is not saved", text: [lateReplyText(open.form.number), "Make the change again if it is still needed."].join(" ") });
          return;
        }
        setNotice(notSaved(res.message, "The change"));
        return;
      }
      stored = true;
      const found = await reopen(next.id ?? null, entry, at);
      setNotice(found ? { ...done, tone: "error", text: found === "landed" ? lateReplyText(open.form.number) : ownText(open.form.number) } : done);
    } catch {
      if (openRun.current === at) setLeaving(null);
      if (stored) {
        // The write landed, and only the read after it failed. After a new entry the ticket closes, because a second try
        // would store the entry twice. After another change it stays, because the reply box can hold typed text.
        if (entry) setOpen((o) => (openRun.current === at ? null : o));
        setNotice({ ...done, tone: "error", text: entry ? "It is saved, but the page could not read the ticket again. Open it from the queue to check it."
          : "It is saved, but the page could not read the ticket again, so it can show old values. Copy any text in the reply box, then open the ticket again from the queue." });
      } else setNotice({ tone: "error", title: "The change may not be saved", text: "The connection dropped. Open the queue to check, then try again." });
    } finally {
      setBusy(false);
    }
  };

  const block = !open ? null : sample ? null : !myEmail ? NO_VIEWER : null;
  const onOwner = (p: Person | null) => {
    if (!open) return;
    const next: TicketForm = { ...open.form, owner: p?.email ?? "", ownerName: p ? p.name || p.email : "" };
    if (next.owner === open.form.owner) return;
    void change(next, ownerPlan(open.form, p),
      { tone: "success", title: p ? ["Ticket", open.form.number, "is now owned by", p.name || p.email].join(" ") : ["Ticket", open.form.number, "has no owner now"].join(" ") }, false);
  };
  const onPriority = (to: Priority) => {
    if (!open || to === open.form.priority) return;
    void change({ ...open.form, priority: to }, priorityPlan(open.form, to),
      { tone: "success", title: ["The priority of", open.form.number, "is", priorityOf(to).label.toLowerCase(), "now"].join(" ") }, false);
  };
  const onStatus = (to: TicketStatus) => {
    if (!open || to === open.form.status) return;
    const at = Date.now();
    void change({ ...open.form, status: to, solvedAt: to === "solved" ? isoTime(at) : "" }, statusPlan(open.form, to, at),
      { tone: "success", title: ["Ticket", open.form.number, "is", statusOf(to).label.toLowerCase(), "now"].join(" ") }, false);
  };
  const onReply = (kind: ReplyKind, body: string, added: FileItem[]) => {
    if (!open) return;
    const at = Date.now();
    const by = { name: me?.name || myEmail, email: myEmail, now: at };
    const nextStatus = statusAfter(open.form.status, kind);
    const entry = { key: String(at), kind, body: body.trim(), author: by.name || "You", authorEmail: myEmail, writtenAt: isoTime(at), position: nextPlace(open.form) };
    const next: TicketForm = {
      ...open.form, replies: [...open.form.replies, entry], storedReplyCount: nextPlace(open.form), lastReplyAt: entry.writtenAt,
      status: nextStatus, solvedAt: nextStatus === open.form.status ? open.form.solvedAt : "", files: [...open.form.files, ...added],
    };
    const words = kind === "note" ? "The note is added" : kind === "customer" ? "The message of the customer is added" : "The reply is recorded";
    void change(next, replyPlan(open.form, kind, body, by, added),
      { tone: "success", title: words, text: nextStatus !== open.form.status ? ["The ticket is", statusOf(nextStatus).label.toLowerCase(), "now."].join(" ") : undefined }, true);
  };

  // ── the header of the app: the page, or the open ticket and its actions ─────
  const actions = !open ? (
    <Button variant="primary" size="sm" icon="Plus" disabled={busy} onClick={startNew}>New ticket</Button>
  ) : open.mode === "edit" ? (
    <>
      <span role="status" className="hidden text-xs text-muted-foreground @[48rem]:inline">
        {slow ? "Approve the change in the card under the app" : dirty && !sample ? "Not saved yet" : ""}
      </span>
      <Button variant="primary" size="sm" icon="Check" loading={busy} disabled={left <= 0} onClick={() => void save()}>
        {open.form.id ? "Save changes" : "Log the ticket"}
      </Button>
    </>
  ) : sample ? (
    <Button variant="secondary" size="sm" icon="Plus" disabled={busy} onClick={() => copySample(open.form)}>Copy to a new ticket</Button>
  ) : myEmail ? (
    <Button variant="secondary" size="sm" icon="Pencil" disabled={busy} onClick={() => leave(() => { setTried(false); setOpen({ ...open, mode: "edit" }); })}>Edit</Button>
  ) : null;

  // ── the pieces of each page ────────────────────────────────────────────────
  // At none left a reload is right only after the last write ended: a reload also takes away its card.
  const budgetView = left === 1 || (left <= 0 && !busy) ? (
    <Alert icon="Info">
      <div className="min-w-0">
        <AlertTitle>{left <= 0 ? "This page can send no more changes" : "One more change fits on this page"}</AlertTitle>
        <AlertDescription>
          {left <= 0
            ? "Reload the page to make more changes. A reload drops any text that is not saved, so copy it first."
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

  const cappedView = capped ? (
    <Alert icon="Info">
      <div className="min-w-0">
        <AlertTitle>Only the first 2,000 tickets show</AlertTitle>
        <AlertDescription>The app holds more tickets than one page reads. The counts, the tiles and the search cover these 2,000 only. A new ticket can be outside them, so it can be missing from the queue.</AlertDescription>
      </div>
    </Alert>
  ) : null;

  const failedView = failed ? (
    <Alert variant="destructive" icon="TriangleAlert">
      <div className="flex min-w-0 flex-1 flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <AlertTitle>The tickets did not load</AlertTitle>
          <AlertDescription>{failed} Check the connection, then try again.</AlertDescription>
        </div>
        <Button variant="secondary" size="sm" icon="RotateCw" onClick={() => void load()}>Try again</Button>
      </div>
    </Alert>
  ) : null;

  const sampleBanner = showSamples ? (
    <Alert icon="Sparkles">
      <div className="flex min-w-0 flex-1 flex-col gap-2 @[48rem]:flex-row @[48rem]:items-center @[48rem]:justify-between">
        <div className="min-w-0">
          <AlertTitle>These are sample tickets</AlertTitle>
          <AlertDescription>Open one to reply, add a note, or change the owner, the priority or the status. Nothing in a sample is saved, and your first ticket takes their place.</AlertDescription>
        </div>
        <div className="flex shrink-0 gap-2">
          <Button variant="ghost" size="sm" onClick={() => setSamplesHidden(true)}>Hide samples</Button>
        </div>
      </div>
    </Alert>
  ) : null;

  const loading = (
    <div className="flex flex-col gap-4" aria-busy="true" aria-label="Loading the tickets">
      <div className="grid grid-cols-2 gap-3 @[64rem]:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-20" />)}</div>
      <Skeleton className="h-9" />
      <Skeleton className="h-64" />
    </div>
  );

  const ownerText = (row: TicketRow) => (row.owner ? row.ownerName || row.owner : "Nobody yet");
  const dueClass = (row: TicketRow) => (isOverdue(row, now) ? "text-xs font-medium text-destructive" : "text-xs text-muted-foreground");

  /** The tickets as a list on a phone, and as a table on a wide page. */
  const listOf = (list: TicketRow[], label: string) => (
    <>
      {/* A phone reads a list of tickets. A table of five columns would scroll to the side. */}
      <ul className="flex flex-col divide-y divide-border rounded-xl border border-border bg-card @[64rem]:hidden" aria-label={label}>
        {list.map((row) => (
          <li key={row.id}>
            <button type="button" onClick={() => void openTicket(row)}
              className="flex w-full items-start justify-between gap-3 px-3 py-3 text-left hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring">
              <span className="flex min-w-0 flex-col gap-0.5">
                <span className="text-sm font-medium text-foreground">{row.subject || "No subject yet"}</span>
                <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
                  {[row.number, row.customer].filter(Boolean).join(" · ")}
                  {row.sample ? <Badge variant="outline">Sample</Badge> : null}
                </span>
                <span className="text-xs text-muted-foreground">{ownerText(row)}</span>
                <span className={dueClass(row)}>{dueText(row, now)}</span>
              </span>
              <span className="flex shrink-0 flex-col items-end gap-1">
                <Badge variant={statusOf(row.status).badge}>{statusOf(row.status).label}</Badge>
                <Badge variant={priorityOf(row.priority).badge}>{priorityOf(row.priority).label}</Badge>
              </span>
            </button>
          </li>
        ))}
      </ul>
      <div className="hidden @[64rem]:block">
        <DataTable
          pageSize={15}
          filterable={false}
          onRowClick={(row) => void openTicket(row as unknown as TicketRow)}
          columns={[
            {
              key: "subject", header: "Ticket", minWidth: "16rem",
              cell: ({ row }: { row: TicketRow }) => (
                <span className="flex min-w-0 flex-col gap-0.5">
                  {/* The subject is the keyboard way into the row: the click of a table row reaches no key. */}
                  <button type="button" onClick={(e) => { e.stopPropagation(); void openTicket(row); }}
                    className="rounded-sm text-left font-medium text-foreground hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
                    {row.subject || "No subject yet"}
                  </button>
                  <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
                    {[row.number, row.customer, channelLabel(row.channel)].filter(Boolean).join(" · ")}
                    {row.sample ? <Badge variant="outline">Sample</Badge> : null}
                  </span>
                </span>
              ),
            },
            { key: "owner", header: "Owner", cell: ({ row }: { row: TicketRow }) => <span className={row.owner ? "text-foreground" : "text-muted-foreground"}>{ownerText(row)}</span> },
            {
              key: "due", header: "Due", nowrap: true,
              cell: ({ row }: { row: TicketRow }) => <span className={isOverdue(row, now) ? "font-medium text-destructive" : "text-foreground"}>{dueText(row, now)}</span>,
            },
            { key: "priority", header: "Priority", nowrap: true, cell: ({ row }: { row: TicketRow }) => <Badge variant={priorityOf(row.priority).badge}>{priorityOf(row.priority).label}</Badge> },
            { key: "status", header: "Status", nowrap: true, cell: ({ row }: { row: TicketRow }) => <Badge variant={statusOf(row.status).badge}>{statusOf(row.status).label}</Badge> },
          ]}
          data={list as unknown as Row[]}
        />
      </div>
    </>
  );

  const tiles = (
    <div className="grid grid-cols-2 gap-3 @[64rem]:grid-cols-4">
      <StatTile label="Open" icon="Inbox" value={summary.open} hint={summary.fresh ? plural(summary.fresh, "new ticket", "new tickets") : "No new ticket"} />
      <StatTile label="Overdue" icon="AlarmClock" value={summary.overdue} hint={summary.overdue ? "Past the due time" : "Nothing is late"} />
      <StatTile label="Nobody owns" icon="UserX" value={summary.unowned} hint={summary.unowned ? "Assign them" : "Each one has an owner"} />
      <StatTile label="Solved" icon="CircleCheck" value={summary.solvedWeek} hint="In the last 7 days" />
    </div>
  );

  const head = (
    <>
      {budgetView}
      {noticeView}
      {/* New is off while a write runs, so the list says why. */}
      {busy ? (
        <p role="status" className="text-xs text-muted-foreground">{slow ? "Approve the change in the card under the app. New is off until then." : "Saving the change"}</p>
      ) : null}
      {failedView}
      {cappedView}
      {sampleBanner}
    </>
  );

  const filterBar = (
    <FilterBar
      search={q}
      onSearchChange={setQ}
      searchPlaceholder="Search tickets"
      filters={[
        {
          id: "status", label: "Status", value: status, onChange: setStatus,
          options: [{ value: OPEN_WORK, label: "Not solved" }, ...STATUSES.map((s) => ({ value: s.id as string, label: s.label })), { value: ANY, label: "Any status" }],
        },
        {
          id: "priority", label: "Priority", value: priority, onChange: setPriority,
          options: [{ value: ANY, label: "Any priority" }, ...PRIORITIES.map((p) => ({ value: p.id as string, label: p.label }))],
        },
        ...(page === "mine" ? [] : [{ id: "unowned", label: "Nobody owns it", active: unowned, count: rows.filter((r) => !r.owner && isOpenWork(r.status)).length }]),
      ]}
      onFilterToggle={(id) => { if (id === "unowned") setUnowned((v) => !v); }}
      sort={{
        options: [{ id: "due", label: "Due first" }, { id: "priority", label: "Priority" }, { id: "newest", label: "Newest" }],
        value: sort, onChange: setSort,
      }}
    />
  );

  const empty = page === "mine" ? (
    myEmail ? (
      <EmptyState icon="User" title="Nothing is yours" description="A ticket shows here when you own it and it is not solved. Pick one from the queue and assign it to you." />
    ) : (
      <EmptyState icon="User" title="The app cannot tell who you are" description="So it cannot show your tickets. Open the app again from Metorite." />
    )
  ) : page === "overdue" ? (
    <EmptyState icon="AlarmClock" title="Nothing is overdue" description="A ticket shows here when its due time passes and it is not solved." />
  ) : (
    <EmptyState
      icon="LifeBuoy"
      title="No tickets yet"
      description="Log each question of a customer as a ticket: who asked, on which channel, what about and by when. Then reply, add notes and solve it."
      action={
        <div className="flex flex-wrap justify-center gap-2">
          {real.length === 0 && samplesHidden ? <Button variant="ghost" size="sm" onClick={() => setSamplesHidden(false)}>Show the samples</Button> : null}
          <Button variant="primary" size="sm" icon="Plus" disabled={busy} onClick={startNew}>New ticket</Button>
        </div>
      }
    />
  );

  const listPage = records === null ? loading : (
    <div className="flex flex-col gap-4">
      {head}
      {page === "queue" && rows.length ? tiles : null}
      {base.length === 0 ? (failed ? null : empty) : (
        <>
          {filterBar}
          {shown.length === 0 ? (
            <EmptyState icon="SearchX" title="No ticket matches" description={filtered ? "Change the search or the filters." : "Each ticket of this page is solved."}
              action={filtered ? <Button variant="secondary" size="sm" onClick={clearFilters}>Clear the filters</Button> : undefined} />
          ) : listOf(shown, page === "mine" ? "My tickets" : page === "overdue" ? "Overdue tickets" : "The queue")}
        </>
      )}
    </div>
  );

  const backLabel = page === "mine" ? "My tickets" : page === "overdue" ? "Overdue" : "The queue";
  const ticketPage = open ? (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Button variant="ghost" size="sm" icon="ArrowLeft"
          onClick={() => leave(() => (open.mode === "edit" && open.form.id
            ? setOpen({ ...open, mode: "view", form: open.before ?? open.form })
            : (setOpen(null), setNotice(null))))}>
          {open.mode === "edit" && open.form.id ? "Back to the ticket" : backLabel}
        </Button>
        <span className="text-xs text-muted-foreground @[48rem]:hidden" role="status">
          {slow ? "Approve the change in the card under the app" : ""}
        </span>
      </div>
      {leaving ? (
        <Alert icon="TriangleAlert">
          <div className="flex min-w-0 flex-1 flex-col gap-2 @[48rem]:flex-row @[48rem]:items-center @[48rem]:justify-between">
            <div className="min-w-0">
              <AlertTitle>{open.mode === "edit" ? "Leave without saving?" : "Leave without adding your text?"}</AlertTitle>
              <AlertDescription>
                {open.mode === "edit"
                  ? ["The changes to ticket", open.form.number, "are not saved, and they are lost when you leave."].join(" ")
                  : "The text in the reply box is not added to the ticket, and it is lost when you leave. So are the files that you attached, and one that still uploads."}
              </AlertDescription>
            </div>
            <div className="flex shrink-0 gap-2">
              <Button variant="ghost" size="sm" onClick={() => setLeaving(null)}>{open.mode === "edit" ? "Keep editing" : "Keep writing"}</Button>
              <Button variant="destructive" size="sm" onClick={() => { const then = leaving; setLeaving(null); then?.(); }}>Leave and lose the changes</Button>
            </div>
          </div>
        </Alert>
      ) : null}
      {budgetView}
      {noticeView}
      {open.mode === "edit" ? (
        <TicketEditor key={String(open.v)} form={open.form} copied={!!open.copied} problems={problems} choices={choices} busy={busy}
          onChange={(change) => setOpen((o) => (o ? { ...o, form: change(o.form) } : o))} />
      ) : (
        <TicketView form={open.form} sample={sample} now={now} door={door} me={{ name: me?.name ?? "", email: myEmail }} choices={choices}
          busy={busy} canWrite={sample || left > 0} block={block} version={open.r}
          onOwner={onOwner} onPriority={onPriority} onStatus={onStatus} onReply={onReply} onDraft={setDrafting} />
      )}
    </div>
  ) : null;

  return (
    <AppShell
      title="Support desk"
      nav={[
        { id: "queue", label: "Queue", icon: "Inbox", meta: openWork.length ? String(openWork.length) : undefined },
        { id: "mine", label: "Mine", icon: "User", meta: mine.length ? String(mine.length) : undefined },
        { id: "overdue", label: "Overdue", icon: "AlarmClock", meta: overdue.length ? String(overdue.length) : undefined },
      ]}
      active={page}
      onNavigate={(id) => leave(() => { setOpen(null); setNotice(null); setPage(id); setUnowned(false); })}
      pageTitle={open ? (open.form.id && !sample ? open.form.number : sample ? [open.form.number, "(sample)"].join(" ") : "New ticket") : undefined}
      actions={actions}
    >
      {() => (open ? ticketPage : listPage)}
    </AppShell>
  );
}
