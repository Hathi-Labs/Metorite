import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  Alert, AlertDescription, AlertTitle, AppShell, Badge, Button, DataTable, EmptyState, FilterBar, Skeleton, StatTile, formatMoney,
  useMe,
} from "@cc/ui/blocks";
import type { PickedFile, Row, StudioDataDoor } from "@cc/ui/blocks";

import {
  approvePlan, changedSince, claimFormOf, claimRowOf, createdId, decisionBlock, formProblems, formTotal, linesOf, mayEdit, newClaim, newKey,
  NO_VIEWER_EDIT, paidPlan, rejectPlan, savePlan, type ClaimForm, type ClaimRow, type Plan,
} from "./data";
import { ClaimEditor, plural, rupees } from "./editor";
import { FIRST_SAVE_TEXT, READ_FAILED, STORED_NOW, sendOnce, type LostWrites } from "./lost";
import { MAX_RECEIPTS, RECEIPT_TYPES, STATUSES, dayText, isoDay, statusOf, summaryOf } from "./expense";
import { copyOfSample, isSampleId, sampleForms, sampleRows } from "./samples";
import { ClaimView } from "./view";

/** The most pages that one read takes: 20 pages of 100 rows. */
const MAX_PAGES = 20;
/** The most rows that one read shows. A full read can leave more rows in the store, and the page then says so. */
export const MAX_ROWS = MAX_PAGES * 100;

/** The rows of a list action, page by page: the door serves at most 100 rows a call. */
async function readAll(door: StudioDataDoor, action: string, args: Record<string, unknown> = {}): Promise<Row[]> {
  const out: Row[] = [];
  for (let page = 0; page < MAX_PAGES; page += 1) {
    const rows = await door.read({ action, args: { ...args, limit: 100, offset: page * 100 } });
    out.push(...rows);
    if (rows.length < 100) break;
  }
  return out;
}

/** The expenses of one saved claim, in their order. */
async function readClaim(door: StudioDataDoor, record: Record<string, unknown>): Promise<ClaimForm> {
  const filter = [{ field: "claim", op: "eq", value: String(record.id) }];
  const lines = await readAll(door, "object:expense_line.list", { filter });
  return claimFormOf(record, linesOf(lines as Record<string, unknown>[]));
}

/** What is open: one claim, in the editor or on its page. */
type Open = { mode: "edit" | "view"; form: ClaimForm; before?: ClaimForm };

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
    return { tone: "error", title: `${what} is not saved`, text: "You declined the change. Your edits are still here. Do it again when you are ready." };
  }
  if (/changed after the card/i.test(message ?? "")) {
    return { tone: "error", title: `${what} is not saved`, text: "The claim changed before you approved the card, so nothing is written. Open the claim again, check it, then try again." };
  }
  return { tone: "error", title: `${what} is not saved`, text: `${message ?? "The change did not go through."} Try again.` };
}

const compact = (paise: number) => formatMoney({ minor: paise, currency: "INR" });
const same = (a?: ClaimForm, b?: ClaimForm) => JSON.stringify(a) === JSON.stringify(b);

export default function Screen({ door }: { door: StudioDataDoor }) {
  const me = useMe();
  const today = isoDay(new Date());

  const [records, setRecords] = useState<Row[] | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [page, setPage] = useState("mine");
  const [open, setOpen] = useState<Open | null>(null);
  const [tried, setTried] = useState<"save" | "send" | null>(null);
  const [busy, setBusy] = useState(false);
  const [samplesHidden, setSamplesHidden] = useState(false);
  const [samples, setSamples] = useState<ClaimForm[] | null>(null);
  const [leaving, setLeaving] = useState<null | (() => void)>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [slow, setSlow] = useState(false);
  const [changes, setChanges] = useState(0);
  // True when the store holds more claims than one read takes.
  const [capped, setCapped] = useState(false);
  // A receipt that the page picks or uploads now. The save waits for it, so a claim never goes without its receipt.
  const [picking, setPicking] = useState(false);
  const [pickError, setPickError] = useState<string | null>(null);
  // The number of the last pick. A pick that the member skipped or left has an older number, and its file is dropped.
  const pickRun = useRef(0);
  // The number of the last open. A record that loads after the member went on has an older number, and it does not open.
  const openRun = useRef(0);
  // The test door of the Studio IDE writes to memory at once, with no card and no limit.
  const left = door.sample ? Number.POSITIVE_INFINITY : CHANGES_PER_PAGE - changes;
  // The writes whose answer was lost. The next save of the same form looks for its own before it sends anything (`lost.ts`).
  const lost = useRef<LostWrites>(new Map());
  const run = (plan: Plan, at: number) => sendOnce(door, lost.current, String(plan.args.id ?? `${sample ? "copy" : "new"}-${at}`), plan, ["number", "title", "claimant_email"], (records ?? []).map((r) => String(r.id)),
    () => { if (!door.sample) setChanges((n) => n + 1); });
  const [q, setQ] = useState("");
  const [status, setStatus] = useState<string | null>(null);
  const [sort, setSort] = useState("newest");

  const load = useCallback(async () => {
    try {
      const claims = await readAll(door, "object:claim.list");
      setCapped(claims.length >= MAX_ROWS && (await door.read({ action: "object:claim.list", args: { limit: 1, offset: MAX_ROWS } })).length > 0);
      setRecords(claims);
      setFailed(null);
      return claims;
    } catch (e) {
      setFailed(e instanceof Error && e.message ? e.message : "The claims did not load.");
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
  // A write on the live app waits for the member to approve its card, under the app. After a moment the page says so.
  useEffect(() => {
    if (!busy || door.sample) {
      setSlow(false);
      return;
    }
    const t = setTimeout(() => setSlow(true), 1200);
    return () => clearTimeout(t);
  }, [busy, door]);

  const real = useMemo(() => (records ?? []).map((r) => claimRowOf(r as Record<string, unknown>)), [records]);
  const showSamples = records !== null && !failed && real.length === 0 && !samplesHidden;
  const sampleSet = useMemo(() => samples ?? sampleForms(today, me), [samples, today, me]);
  const rows = useMemo(() => (showSamples ? sampleRows(sampleSet) : real), [showSamples, sampleSet, real]);
  const myEmail = (me?.email ?? "").trim().toLowerCase();
  const isMine = useCallback((r: { claimantEmail: string }) => !!myEmail && r.claimantEmail.trim().toLowerCase() === myEmail, [myEmail]);

  // With no viewer, the page cannot tell whose claim is whose, so My claims shows each claim.
  const mine = useMemo(() => (myEmail ? rows.filter(isMine) : rows), [rows, isMine, myEmail]);
  const matches = useCallback((r: ClaimRow) => {
    const text = q.trim().toLowerCase();
    return !text || [r.number, r.title, r.claimant, r.team, r.paymentRef].join(" ").toLowerCase().includes(text);
  }, [q]);
  const shown = useMemo(() => {
    const list = mine.filter((r) => (!status || r.status === status) && matches(r));
    return [...list].sort((a, b) =>
      sort === "amount" ? b.total - a.total : sort === "status" ? STATUSES.findIndex((s) => s.id === a.status) - STATUSES.findIndex((s) => s.id === b.status)
        : b.number.localeCompare(a.number));
  }, [mine, status, sort, matches]);
  const waiting = useMemo(() => rows.filter((r) => r.status === "submitted" && !isMine(r))
    .sort((a, b) => (a.submittedOn || "9999").localeCompare(b.submittedOn || "9999")), [rows, isMine]);
  const ownWaiting = rows.filter((r) => r.status === "submitted" && isMine(r)).length;
  const toPay = useMemo(() => rows.filter((r) => r.status === "approved")
    .sort((a, b) => (a.decidedOn || "9999").localeCompare(b.decidedOn || "9999")), [rows]);
  const summary = summaryOf(mine, today);
  const payTotal = toPay.reduce((s, r) => s + r.total, 0);
  const waitTotal = waiting.reduce((s, r) => s + r.total, 0);

  // ── open, save, decide and leave ───────────────────────────────────────────
  const openClaim = async (row: ClaimRow) => {
    openRun.current += 1;
    const run = openRun.current;
    setTried(null);
    setNotice(null);
    if (isSampleId(row.id)) {
      const form = sampleSet.find((f) => f.id === row.id);
      if (form) setOpen({ mode: "view", form, before: form });
      return;
    }
    const record = (records ?? []).find((r) => String(r.id) === row.id) as Record<string, unknown> | undefined;
    if (!record) return;
    try {
      const form = await readClaim(door, record);
      if (run !== openRun.current) return;
      if (!failed) lost.current.delete(row.id);
      setOpen({ mode: "view", form, before: form });
    } catch {
      if (run !== openRun.current) return;
      setNotice({ tone: "error", title: "The claim did not open", text: "Its expenses did not load. Check the connection, then try again." });
    }
  };

  const startNew = () => {
    openRun.current += 1;
    setTried(null);
    // A claim takes the email of the session. With none, the claim would name nobody, so the screen files none.
    if (!myEmail) {
      setNotice({ tone: "error", title: "You cannot file a claim here", text: NO_VIEWER_EDIT });
      return;
    }
    setNotice(null);
    setOpen({ mode: "edit", form: newClaim(real.map((r) => r.number), today, me) });
  };

  const dirty = !!open && open.mode === "edit" && !same(open.form, open.before);
  const sample = !!open && isSampleId(open.form.id);
  const problems = open && tried ? formProblems(open.form, tried === "send", today, sample ? undefined : open.before) : {};

  /** Stop the wait for a receipt. Its file reaches no claim, also when the upload ends later. */
  const dropPick = () => {
    pickRun.current += 1;
    setPicking(false);
    setPickError(null);
  };

  /** Leave the open claim. A change that is not saved, or a receipt that still uploads, asks first. */
  const leave = (then: () => void) => {
    const go = () => { openRun.current += 1; dropPick(); then(); };
    if ((dirty && !sample) || picking) setLeaving(() => go);
    else go();
  };

  /** Ask the page for one receipt. The file goes to the claim that was open at the click, and to no other claim. */
  const pickReceipt = () => {
    if (!door.pickFile || picking || busy || !open || open.form.receipts.length >= MAX_RECEIPTS) return;
    pickRun.current += 1;
    const run = pickRun.current;
    setPicking(true);
    setPickError(null);
    // No wait before the door call: the click of the member must reach the page at once, so the picker opens.
    let asked: Promise<PickedFile | null>;
    try {
      asked = door.pickFile({ object: "claim", field: "receipts", accept: RECEIPT_TYPES });
    } catch (e) {
      asked = Promise.reject(e);
    }
    asked.then(
      (file) => {
        if (run !== pickRun.current) return;
        setPicking(false);
        if (!file) return;
        const receipt = { key: newKey(), id: file.id, name: file.name, mime: file.mime, size: file.size };
        setOpen((o) => (o && o.mode === "edit" ? { ...o, form: { ...o.form, receipts: [...o.form.receipts, receipt] } } : o));
      },
      (e: unknown) => {
        if (run !== pickRun.current) return;
        setPicking(false);
        setPickError(e instanceof Error && e.message ? e.message : "The file did not upload. Try again.");
      },
    );
  };

  /**
   * True when the page still shows what the write `at` started from, or the page of the same record. The member can open
   * another one while the card waits, and the end of the write must not replace it.
   */
  const stillOpen = (o: Open | null, id: string | null, at: number) => openRun.current === at || (!!id && o?.mode === "view" && o.form.id === id);

  /** Read the list and the claim `id` again after a write, and show the claim. A leave question of before is out of date. */
  const reopen = async (id: string | null, at: number) => {
    const fresh = await load();
    const record = id ? (fresh ?? []).find((r) => String(r.id) === id) as Record<string, unknown> | undefined : undefined;
    const form = record ? await readClaim(door, record) : null;
    setSamplesHidden(false);
    if (openRun.current === at) setLeaving(null);
    setOpen((o) => (!stillOpen(o, id, at) ? o : form ? { mode: "view", form, before: form } : null));
  };

  /**
   * Read the claim again just before a write, and compare it with the read of the page. When another member decided
   * it, or changed any field that a save writes (the claim, an expense or a receipt), write nothing: show the claim as
   * it is now, and say so. Answers the rows of the list, or null when the write must not go. A new claim needs no check.
   *
   * Each update also names `receipts`, so the platform keeps the time of the claim that its card read, and refuses the
   * write when the claim changed before Approve (`record_changed`).
   */
  const checkFresh = async (at: number): Promise<Row[] | null> => {
    if (!open?.form.id || !open.before) return records ?? [];
    const unread: Notice = lost.current.has(open.form.id) ? { tone: "error", title: `The change to claim ${open.form.number} may be saved`, text: READ_FAILED }
      : { tone: "error", title: "The claim could not be checked", text: "Nothing is saved. Check the connection, then try again." };
    const fresh = await load();
    if (!fresh) {
      setNotice(unread);
      return null;
    }
    const record = fresh.find((r) => String(r.id) === open.form.id) as Record<string, unknown> | undefined;
    let now: ClaimForm | null = null;
    try {
      now = record ? await readClaim(door, record) : null;
    } catch {
      setNotice(unread);
      return null;
    }
    if (changedSince(open.before, now)) {
      if (openRun.current === at) setLeaving(null);
      setOpen((o) => (!stillOpen(o, open.form.id ?? null, at) ? o : now ? { mode: "view", form: now, before: now } : null));
      if (now && lost.current.has(open.form.id)) {
        lost.current.delete(open.form.id);
        setNotice({ tone: "error", title: `Check claim ${open.form.number}`, text: STORED_NOW });
        return null;
      }
      setNotice({ tone: "error", title: `Claim ${open.form.number} changed. Check it, then try again.`,
        text: open.mode === "edit"
          ? "Another member changed or decided it after you opened it. Nothing is saved, and your edits are not kept. Receipts that you added are not kept either. Edit it again if it still needs your change."
          : "Another member changed or decided it after you opened it. Nothing is saved." });
      return null;
    }
    return fresh;
  };

  const save = async (send: boolean) => {
    if (!open || busy || picking || left <= 0) return;
    if (!myEmail) {
      setNotice({ tone: "error", title: "The claim is not saved", text: NO_VIEWER_EDIT });
      return;
    }
    setTried(send ? "send" : "save");
    const found = formProblems(open.form, send, today, sample ? undefined : open.before);
    if (Object.keys(found).length) {
      setNotice({ tone: "error", title: "The claim is not saved yet", text: `Fix ${Object.keys(found).length === 1 ? "the field" : "the fields"} marked in red, then try again.` });
      return;
    }
    // A sample saves as a new draft claim, with the next real number, in the name of the member. It keeps the title and
    // the expenses. It takes no person, team, note or decision of the sample, because those are made up.
    const form: ClaimForm = sample ? copyOfSample(open.form, real.map((r) => r.number), today, me) : open.form;
    const plan = savePlan(form, send, today, sample ? undefined : open.before);
    const at = openRun.current;
    setLeaving(null);
    setBusy(true);
    setNotice(null);
    let stored = false;
    try {
      if (!sample && !(await checkFresh(at))) return;
      // One write: the claim, its expenses and its receipts. On the live app it is one approval.
      const res = await run(plan, at);
      if (res.unsure) {
        if (sample || (await checkFresh(at))) setNotice({ tone: "error", title: `Claim ${form.number} may not be saved`, text: res.message });
        void load();
        return;
      }
      if (!res.ok) {
        setNotice(notSaved(res.message, `Claim ${form.number}`));
        return;
      }
      stored = true;
      await reopen(form.id ?? createdId(res.data), at);
      setTried(null);
      setNotice(res.edited ? { tone: "error", title: "Check the claim", text: FIRST_SAVE_TEXT } : send
        ? { tone: "success", title: `Claim ${form.number} is sent for approval`, text: "Another person approves it on the Approvals page." }
        : { tone: "success", title: `Claim ${form.number} is saved` });
    } catch {
      if (openRun.current === at) setLeaving(null);
      if (stored) {
        // The write landed, and only the read after it failed. The editor closes, because a second save would file it twice.
        setOpen((o) => (openRun.current === at ? null : o));
        setNotice({ tone: "success", title: `Claim ${form.number} is saved`, text: "The page could not read it again. Open it from the list to check it." });
      } else setNotice({ tone: "error", title: `Claim ${form.number} may not be saved`, text: "The connection dropped. Open the list to check, then try again." });
    } finally {
      setBusy(false);
    }
  };

  /** One decision: approve, reject or paid. A sample changes on this page only. */
  const decide = async (next: ClaimForm, plan: Plan | null, done: Notice) => {
    if (!open || busy) return;
    if (sample) {
      setSamples(sampleSet.map((f) => (f.id === next.id ? next : f)));
      setOpen({ mode: "view", form: next, before: next });
      setNotice({ ...done, text: [done.text, "Nothing is saved, because this is a sample claim."].filter(Boolean).join(" ") });
      return;
    }
    if (!plan || left <= 0) return;
    const at = openRun.current;
    setLeaving(null);
    setBusy(true);
    setNotice(null);
    try {
      if (!(await checkFresh(at))) return;
      const res = await run(plan, at);
      if (res.unsure) {
        if (await checkFresh(at)) setNotice({ tone: "error", title: "The decision may not be saved", text: res.message });
        void load();
        return;
      }
      if (!res.ok) {
        setNotice(notSaved(res.message, "The decision"));
        return;
      }
      await reopen(next.id ?? null, at);
      setNotice(done);
    } catch {
      if (openRun.current === at) setLeaving(null);
      setNotice({ tone: "error", title: "The decision may not be saved", text: "The connection dropped. Open the list to check, then try again." });
    } finally {
      setBusy(false);
    }
  };

  const by = { name: me?.name || me?.email || "", email: myEmail, today };
  // The screen refuses a decision of the person who filed the claim, and fails closed when it cannot tell who that is.
  // A sample in the name of a colleague can be decided, and a sample in the name of the viewer cannot, as a real claim.
  const block = !open ? null : decisionBlock(open.form, myEmail);
  const approve = () => {
    if (!open || block) return;
    const next: ClaimForm = { ...open.form, status: "approved", decidedBy: by.name, decidedByEmail: by.email, decidedOn: today, rejectionReason: "" };
    void decide(next, approvePlan(open.form, by),
      { tone: "success", title: `Claim ${open.form.number} is approved`, text: `It waits on the To pay page for ${rupees(formTotal(next))}.` });
  };
  const reject = (reason: string) => {
    if (!open || block) return;
    const next: ClaimForm = { ...open.form, status: "rejected", rejectionReason: reason.trim(), decidedBy: by.name, decidedByEmail: by.email, decidedOn: today };
    void decide(next, rejectPlan(open.form, reason, by), { tone: "success", title: `Claim ${open.form.number} is rejected`, text: "The person who filed it sees your reason on the claim." });
  };
  const paid = (paidOn: string, reference: string) => {
    if (!open || block) return;
    const next: ClaimForm = { ...open.form, status: "paid", paidOn, paymentRef: reference.trim(), paidBy: by.name };
    void decide(next, paidPlan(open.form, paidOn, reference, by),
      { tone: "success", title: `Claim ${open.form.number} is marked as paid`, text: `Paid on ${dayText(paidOn)}, reference ${reference.trim()}.` });
  };

  // ── the header of the app: the page, or the open claim and its actions ──────
  // Only the person who filed a claim changes it. A sample of a made-up colleague is not the viewer's either. A viewer
  // with no email changes no claim.
  const canEdit = !!open && mayEdit(open.form, myEmail);
  const actions = !open ? (
    <Button variant="primary" size="sm" icon="Plus" disabled={busy} onClick={startNew}>New claim</Button>
  ) : open.mode === "edit" ? (
    <>
      <span role="status" className="hidden text-xs text-muted-foreground @[48rem]:inline">
        {slow ? "Approve the change in the card under the app" : picking ? "Waiting for the receipt" : dirty && !sample ? "Not saved yet" : ""}
      </span>
      {sample ? (
        <Button variant="primary" size="sm" icon="Check" loading={busy} disabled={picking || left <= 0} onClick={() => void save(false)}>Save as a new claim</Button>
      ) : open.form.status === "submitted" ? (
        <Button variant="primary" size="sm" icon="Check" loading={busy} disabled={picking || left <= 0} onClick={() => void save(true)}>Save changes</Button>
      ) : (
        <>
          <Button variant="secondary" size="sm" disabled={busy || picking || left <= 0} onClick={() => void save(false)}>Save draft</Button>
          <Button variant="primary" size="sm" icon="Send" loading={busy} disabled={picking || left <= 0} onClick={() => void save(true)}>Send for approval</Button>
        </>
      )}
    </>
  ) : canEdit ? (
    <Button variant="secondary" size="sm" icon="Pencil" disabled={busy} onClick={() => { setTried(null); setOpen({ ...open, mode: "edit" }); }}>Edit</Button>
  ) : null;

  // ── the pieces of each page ────────────────────────────────────────────────
  const budgetView = left <= 1 ? (
    <Alert icon="Info">
      <div className="min-w-0">
        <AlertTitle>{left <= 0 ? "This page has sent its 5 changes" : "One more change fits on this page"}</AlertTitle>
        <AlertDescription>
          {left <= 0
            ? "Reload the page to make more changes. A reload drops any edit and any receipt that is not saved, so save first."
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

  const cappedView = capped ? (
    <Alert icon="Info">
      <div className="min-w-0">
        <AlertTitle>Only the first 2,000 claims show</AlertTitle>
        <AlertDescription>The app holds more claims than one page reads. The counts, the tiles and the search cover these 2,000 only. A new claim can be outside them, so it can be missing from the lists.</AlertDescription>
      </div>
    </Alert>
  ) : null;

  const failedView = failed ? (
    <Alert variant="destructive" icon="TriangleAlert">
      <div className="flex min-w-0 flex-1 flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <AlertTitle>The claims did not load</AlertTitle>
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
          <AlertTitle>These are sample claims</AlertTitle>
          <AlertDescription>Open one to approve, reject or mark it paid. Nothing in a sample is saved, and your first claim takes their place.</AlertDescription>
        </div>
        <div className="flex shrink-0 gap-2">
          <Button variant="ghost" size="sm" onClick={() => setSamplesHidden(true)}>Hide samples</Button>
        </div>
      </div>
    </Alert>
  ) : null;

  const loading = (
    <div className="flex flex-col gap-4" aria-busy="true" aria-label="Loading the claims">
      <div className="grid grid-cols-2 gap-3 @[64rem]:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-20" />)}</div>
      <Skeleton className="h-9" />
      <Skeleton className="h-64" />
    </div>
  );

  const metaOf = (row: ClaimRow, who: boolean) => [row.number, who ? row.claimant : "", plural(row.lineCount, "expense", "expenses")].filter(Boolean).join(" · ");
  const receiptHint = (row: ClaimRow) => (row.receiptCount ? plural(row.receiptCount, "receipt", "receipts") : "No receipt");
  const dateOf = (row: ClaimRow) =>
    row.status === "paid" ? `Paid ${dayText(row.paidOn)}`
      : row.status === "approved" ? `Approved ${dayText(row.decidedOn)}`
        : row.submittedOn ? `Sent ${dayText(row.submittedOn)}` : "Not sent yet";

  /** The claims as a list on a phone, and as a table on a wide page. `who` adds the name of the person who filed it. */
  const listOf = (list: ClaimRow[], label: string, who: boolean) => (
    <>
      {/* A phone reads a list of claims. A table of five columns would scroll to the side. */}
      <ul className="flex flex-col divide-y divide-border rounded-xl border border-border bg-card @[64rem]:hidden" aria-label={label}>
        {list.map((row) => (
          <li key={row.id}>
            <button type="button" onClick={() => void openClaim(row)}
              className="flex w-full items-start justify-between gap-3 px-3 py-3 text-left hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring">
              <span className="flex min-w-0 flex-col gap-0.5">
                <span className="text-sm font-medium text-foreground">{row.title || "No title yet"}</span>
                <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
                  {metaOf(row, who)}
                  {row.sample ? <Badge variant="outline">Sample</Badge> : null}
                </span>
                <span className="text-xs text-muted-foreground">{[dateOf(row), receiptHint(row)].join(" · ")}</span>
              </span>
              <span className="flex shrink-0 flex-col items-end gap-1">
                <span className="text-sm font-medium tabular-nums text-foreground">{rupees(row.total)}</span>
                <Badge variant={statusOf(row.status).badge}>{statusOf(row.status).label}</Badge>
              </span>
            </button>
          </li>
        ))}
      </ul>
      <div className="hidden @[64rem]:block">
        <DataTable
          pageSize={12}
          filterable={false}
          onRowClick={(row) => void openClaim(row as unknown as ClaimRow)}
          columns={[
            {
              key: "title", header: "Claim", minWidth: "14rem",
              cell: ({ row }: { row: ClaimRow }) => (
                <span className="flex min-w-0 flex-col gap-0.5">
                  {/* The title is the keyboard way into the row: the click of a table row reaches no key. */}
                  <button type="button" onClick={(e) => { e.stopPropagation(); void openClaim(row); }}
                    className="rounded-sm text-left font-medium text-foreground hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
                    {row.title || "No title yet"}
                  </button>
                  <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
                    {metaOf(row, who)}
                    {row.sample ? <Badge variant="outline">Sample</Badge> : null}
                  </span>
                </span>
              ),
            },
            {
              key: "submittedOn", header: "When", nowrap: true,
              cell: ({ row }: { row: ClaimRow }) => (
                <span className="flex flex-col">
                  <span className="text-foreground">{dateOf(row)}</span>
                  <span className={row.receiptCount || row.status === "draft" ? "text-xs text-muted-foreground" : "text-xs text-destructive"}>{receiptHint(row)}</span>
                </span>
              ),
            },
            { key: "status", header: "Status", nowrap: true, cell: ({ row }: { row: ClaimRow }) => <Badge variant={statusOf(row.status).badge}>{statusOf(row.status).label}</Badge> },
            {
              key: "total", header: "Amount", align: "right", nowrap: true,
              cell: ({ row }: { row: ClaimRow }) => <span className="tabular-nums text-foreground">{rupees(row.total)}</span>,
            },
          ]}
          data={list as unknown as Row[]}
        />
      </div>
    </>
  );

  const tiles = (
    <div className="grid grid-cols-2 gap-3 @[64rem]:grid-cols-4">
      <StatTile label="Waiting" icon="Hourglass" value={compact(summary.waitingAmount)}
        hint={summary.waitingCount ? plural(summary.waitingCount, "claim", "claims") : "Nothing waits"} />
      <StatTile label="To be paid" icon="BadgeCheck" value={compact(summary.toPayAmount)}
        hint={summary.toPayCount ? plural(summary.toPayCount, "claim", "claims") : "Nothing to pay"} />
      <StatTile label="Paid this month" icon="Wallet" value={compact(summary.paidAmount)}
        hint={plural(summary.paidCount, "claim", "claims")} />
      <StatTile label="Drafts" icon="FilePen" value={summary.drafts} hint="Not sent yet" />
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

  const minePage = records === null ? loading : (
    <div className="flex flex-col gap-4">
      {head}
      {mine.length === 0 ? (
        failed ? null : (
          <EmptyState
            icon="Receipt"
            title="No expense claims yet"
            description="File a claim for the money you spent on work: one line for each bill, with a photo or a PDF of the receipt."
            action={
              <div className="flex flex-wrap justify-center gap-2">
                {real.length === 0 && samplesHidden ? <Button variant="ghost" size="sm" onClick={() => setSamplesHidden(false)}>Show the samples</Button> : null}
                <Button variant="primary" size="sm" icon="Plus" disabled={busy} onClick={startNew}>New claim</Button>
              </div>
            }
          />
        )
      ) : (
        <>
          {tiles}
          {myEmail ? null : <p className="text-sm text-muted-foreground">The app cannot tell who you are, so this page shows each claim.</p>}
          <FilterBar
            search={q}
            onSearchChange={setQ}
            searchPlaceholder="Search claims"
            filters={STATUSES.map((s) => ({ id: s.id, label: s.label, active: status === s.id, count: mine.filter((r) => r.status === s.id).length }))}
            onFilterToggle={(id) => setStatus((cur) => (cur === id ? null : id))}
            sort={{
              options: [{ id: "newest", label: "Newest first" }, { id: "amount", label: "Largest amount" }, { id: "status", label: "By status" }],
              value: sort, onChange: setSort,
            }}
          />
          {shown.length === 0 ? (
            <EmptyState icon="SearchX" title="No claim matches" description="Change the search or the filters."
              action={<Button variant="secondary" size="sm" onClick={() => { setQ(""); setStatus(null); }}>Clear the filters</Button>} />
          ) : listOf(shown, "My expense claims", !myEmail)}
        </>
      )}
    </div>
  );

  const searchOnly = (
    <FilterBar search={q} onSearchChange={setQ} searchPlaceholder="Search by title, number or person" filters={[]} onFilterToggle={() => undefined} />
  );

  const approvalsShown = waiting.filter(matches);
  const approvalsPage = records === null ? loading : (
    <div className="flex flex-col gap-4">
      {head}
      {ownWaiting ? (
        <p className="text-sm text-muted-foreground">{plural(ownWaiting, "claim of yours waits", "claims of yours wait")} for another person to approve.</p>
      ) : null}
      {waiting.length === 0 ? (
        failed ? null : (
          <EmptyState icon="Inbox" title="Nothing waits for your approval"
            description="A claim shows here when a colleague sends it for approval. The oldest comes first. Your own claims never show here." />
        )
      ) : (
        <>
          <p className="text-sm text-muted-foreground">
            {plural(waiting.length, "claim waits", "claims wait")} for a decision, {rupees(waitTotal)} in all. Open one to check its receipts and approve or reject it.
          </p>
          {searchOnly}
          {approvalsShown.length === 0 ? (
            <EmptyState icon="SearchX" title="No claim matches" description="Change the search."
              action={<Button variant="secondary" size="sm" onClick={() => setQ("")}>Clear the search</Button>} />
          ) : listOf(approvalsShown, "Claims that wait for approval", true)}
        </>
      )}
    </div>
  );

  const payShown = toPay.filter(matches);
  const payPage = records === null ? loading : (
    <div className="flex flex-col gap-4">
      {head}
      {toPay.length === 0 ? (
        failed ? null : (
          <EmptyState icon="Wallet" title="Nothing to pay"
            description="An approved claim shows here until finance pays it and marks it paid with the reference of the transfer." />
        )
      ) : (
        <>
          <p className="text-sm text-muted-foreground">
            {plural(toPay.length, "approved claim waits", "approved claims wait")} for payment, {rupees(payTotal)} in all. The oldest approval comes first.
          </p>
          {searchOnly}
          {payShown.length === 0 ? (
            <EmptyState icon="SearchX" title="No claim matches" description="Change the search."
              action={<Button variant="secondary" size="sm" onClick={() => setQ("")}>Clear the search</Button>} />
          ) : listOf(payShown, "Approved claims to pay", true)}
        </>
      )}
    </div>
  );

  const backLabel = page === "approvals" ? "All approvals" : page === "pay" ? "All claims to pay" : "My claims";
  const claimPage = open ? (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Button variant="ghost" size="sm" icon="ArrowLeft"
          onClick={() => leave(() => (open.mode === "edit" && open.form.id && !sample
            ? setOpen({ mode: "view", form: open.before ?? open.form, before: open.before })
            : (setOpen(null), setNotice(null))))}>
          {open.mode === "edit" && open.form.id ? "Back to the claim" : backLabel}
        </Button>
        <span className="text-xs text-muted-foreground @[48rem]:hidden" role="status">
          {slow ? "Approve the change in the card under the app" : picking ? "Waiting for the receipt" : ""}
        </span>
      </div>
      {leaving ? (
        <Alert icon="TriangleAlert">
          <div className="flex min-w-0 flex-1 flex-col gap-2 @[48rem]:flex-row @[48rem]:items-center @[48rem]:justify-between">
            <div className="min-w-0">
              <AlertTitle>Leave without saving?</AlertTitle>
              <AlertDescription>The changes to claim {open.form.number} are not saved, and they are lost when you leave. So are the receipts that you added, and one that still uploads.</AlertDescription>
            </div>
            <div className="flex shrink-0 gap-2">
              <Button variant="ghost" size="sm" onClick={() => setLeaving(null)}>Keep editing</Button>
              <Button variant="destructive" size="sm" onClick={() => { const then = leaving; setLeaving(null); then?.(); }}>Leave and lose the changes</Button>
            </div>
          </div>
        </Alert>
      ) : null}
      {budgetView}
      {noticeView}
      {open.mode === "edit" ? (
        <ClaimEditor form={open.form} sample={sample} problems={problems} today={today} door={door}
          busy={busy} picking={picking} pickError={pickError} onPick={pickReceipt} onSkipPick={dropPick}
          onChange={(change) => setOpen((o) => (o ? { ...o, form: change(o.form) } : o))} />
      ) : (
        <ClaimView form={open.form} sample={sample} today={today} door={door} block={block} busy={busy} canWrite={sample || left > 0}
          onApprove={approve} onReject={reject} onPaid={paid} />
      )}
    </div>
  ) : null;

  return (
    <AppShell
      title="Expense claims"
      nav={[
        { id: "mine", label: "My claims", icon: "Receipt", meta: myEmail && mine.length ? String(mine.length) : undefined },
        { id: "approvals", label: "Approvals", icon: "Inbox", meta: waiting.length ? String(waiting.length) : undefined },
        { id: "pay", label: "To pay", icon: "Wallet", meta: toPay.length ? String(toPay.length) : undefined },
      ]}
      active={page}
      onNavigate={(id) => leave(() => { setOpen(null); setNotice(null); setPage(id); })}
      pageTitle={open ? (open.form.id && !sample ? open.form.number : sample ? [open.form.number, "(sample)"].join(" ") : "New claim") : undefined}
      actions={actions}
    >
      {() => (open ? claimPage : page === "approvals" ? approvalsPage : page === "pay" ? payPage : minePage)}
    </AppShell>
  );
}
