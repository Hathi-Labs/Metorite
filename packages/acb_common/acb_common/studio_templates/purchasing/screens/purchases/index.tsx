import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  Alert, AlertDescription, AlertTitle, AppShell, Badge, Button, DataTable, EmptyState, FilterBar, Skeleton, StatTile, formatMoney,
  useChangesLeft, useMe,
} from "@cc/ui/blocks";
import type { Row, StudioDataDoor } from "@cc/ui/blocks";

import { FIRST_SAVE_TEXT, READ_FAILED, STORED_NOW, sendOnce, type LostWrites } from "./lost";
import {
  approvePlan, changedSince, createdId, firstChoice, formProblems, itemsOf, newRequest, nextPo, quotesOf, receivedPlan, rejectPlan, requestFormOf,
  requestRowOf, rowOf, savePlan, type Plan, type RequestForm, type RequestRow,
} from "./data";
import { RequestEditor, plural, rupees } from "./editor";
import {
  STATUSES, dayText, expectedSpend, isDueSoon, isEditable, isoDay, neededText, paiseOf, statusOf, summaryOf,
} from "./purchase";
import { isSampleId, sampleForms, sampleRows } from "./samples";
import { RequestView } from "./view";

/** The rows of a list action, page by page: the door serves at most 100 rows a call. */
async function readAll(door: StudioDataDoor, action: string, args: Record<string, unknown> = {}): Promise<Row[]> {
  const out: Row[] = [];
  for (let page = 0; page < 20; page += 1) {
    const rows = await door.read({ action, args: { ...args, limit: 100, offset: page * 100 } });
    out.push(...rows);
    if (rows.length < 100) break;
  }
  return out;
}

/** The items and the quotes of one saved request, in their order. */
async function readRequest(door: StudioDataDoor, record: Record<string, unknown>): Promise<RequestForm> {
  const id = String(record.id);
  const filter = [{ field: "request", op: "eq", value: id }];
  const [items, quotes] = await Promise.all([
    readAll(door, "object:request_item.list", { filter }),
    readAll(door, "object:vendor_quote.list", { filter }),
  ]);
  return requestFormOf(record, itemsOf(items as Record<string, unknown>[]), quotesOf(quotes as Record<string, unknown>[]));
}

/** What is open: one request, in the editor or on its page. */
type Open = { mode: "edit" | "view"; form: RequestForm; before?: RequestForm };

/** The result of the last action, shown at the top of the page. A screen sits in a frame as tall as its content, so a
 * toast or a dialog of the frame can draw out of sight: each result and each question stays in the page. */
type Notice = { tone: "success" | "error"; title: string; text?: string };

type Vendor = { name: string; quotes: number; won: number; wonValue: number; sample: boolean };

/** The words of a write that did not land, with the next step. */
function notSaved(message: string | undefined, what: string): Notice {
  return /declined/i.test(message ?? "")
    ? { tone: "error", title: `${what} is not saved`, text: "You declined the change. Do it again when you are ready." }
    : { tone: "error", title: `${what} is not saved`, text: `${message ?? "The change did not go through."} Try again.` };
}

const compact = (paise: number) => formatMoney({ minor: paise, currency: "INR" });
const same = (a?: RequestForm, b?: RequestForm) => JSON.stringify(a) === JSON.stringify(b);

export default function Screen({ door }: { door: StudioDataDoor }) {
  const me = useMe();
  const today = isoDay(new Date());

  const [records, setRecords] = useState<Row[] | null>(null);
  const [quoteRecords, setQuoteRecords] = useState<Row[]>([]);
  const [failed, setFailed] = useState<string | null>(null);
  const [page, setPage] = useState("requests");
  const [open, setOpen] = useState<Open | null>(null);
  const [choice, setChoice] = useState<string | null>(null);
  const [tried, setTried] = useState<"save" | "send" | null>(null);
  const [busy, setBusy] = useState(false);
  const [samplesHidden, setSamplesHidden] = useState(false);
  const [samples, setSamples] = useState<RequestForm[] | null>(null);
  const [leaving, setLeaving] = useState<null | (() => void)>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  // The page counts the changes, and the app only asks. `slow` is true while an approval card waits.
  const { left, card: slow } = useChangesLeft(door, busy);
  // The writes whose answer was lost. The next save of the same form looks for its own before it sends anything (`lost.ts`).
  const lost = useRef<LostWrites>(new Map());
  // The number of the last form or record that the member opened, so a lost write never counts for another one.
  const formRun = useRef(0);
  const run = (plan: Plan) => sendOnce(door, lost.current, String(plan.args.id ?? `${sample ? "copy" : "new"}-${formRun.current}`), plan, ["number", "title", "requester_email"], (records ?? []).map((r) => String(r.id)));
  const [q, setQ] = useState("");
  const [status, setStatus] = useState<string | null>(null);
  const [mineOnly, setMineOnly] = useState(false);
  const [sort, setSort] = useState("newest");

  const load = useCallback(async () => {
    try {
      const [requests, quotes] = await Promise.all([readAll(door, "object:request.list"), readAll(door, "object:vendor_quote.list")]);
      setRecords(requests);
      setQuoteRecords(quotes);
      setFailed(null);
      return requests;
    } catch (e) {
      setFailed(e instanceof Error && e.message ? e.message : "The requests did not load.");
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
  const real = useMemo(() => (records ?? []).map((r) => requestRowOf(r as Record<string, unknown>)), [records]);
  const showSamples = records !== null && !failed && real.length === 0 && !samplesHidden;
  const sampleSet = useMemo(() => samples ?? sampleForms(today), [samples, today]);
  const rows = useMemo(() => (showSamples ? sampleRows(sampleSet, today) : real), [showSamples, sampleSet, real, today]);
  const myEmail = (me?.email ?? "").toLowerCase();
  const isMine = useCallback((r: { requesterEmail: string }) => !!myEmail && r.requesterEmail.toLowerCase() === myEmail, [myEmail]);

  const shown = useMemo(() => {
    const text = q.trim().toLowerCase();
    const list = rows.filter((r) => (!status || r.status === status) && (!mineOnly || isMine(r))
      && (!text || [r.number, r.title, r.team, r.requestedBy, r.vendor, r.poNumber].join(" ").toLowerCase().includes(text)));
    return [...list].sort((a, b) =>
      sort === "amount" ? expectedSpend(b) - expectedSpend(a)
        : sort === "needed" ? (a.neededBy || "9999").localeCompare(b.neededBy || "9999")
          : b.number.localeCompare(a.number));
  }, [rows, q, status, mineOnly, sort, isMine]);

  const waiting = useMemo(() => rows.filter((r) => r.status === "submitted")
    .sort((a, b) => (a.neededBy || "9999").localeCompare(b.neededBy || "9999")), [rows]);
  const summary = summaryOf(rows, today);
  const po = nextPo(real, today);

  // ── open, save, decide and leave ───────────────────────────────────────────
  const openRequest = async (row: RequestRow) => {
    // The end of a save shows its own record, so no other one opens until then.
    if (busy) {
      setNotice({ tone: "error", title: "A change is still on its way", text: slow ? "Approve the change in the card under the app first." : "Open the request when the change ends." });
      return;
    }
    formRun.current += 1;
    const at = formRun.current;
    setTried(null);
    setNotice(null);
    if (isSampleId(row.id)) {
      const form = sampleSet.find((f) => f.id === row.id);
      if (form) {
        setOpen({ mode: "view", form, before: form });
        setChoice(firstChoice(form, today));
      }
      return;
    }
    const record = (records ?? []).find((r) => String(r.id) === row.id) as Record<string, unknown> | undefined;
    if (!record) return;
    try {
      const form = await readRequest(door, record);
      // Another request or a new one is open by now, so a late answer replaces nothing.
      if (at !== formRun.current) return;
      if (!failed) lost.current.delete(row.id);
      setOpen({ mode: "view", form, before: form });
      setChoice(firstChoice(form, today));
    } catch {
      if (at === formRun.current) setNotice({ tone: "error", title: "The request did not open", text: "Its items did not load. Check the connection, then try again." });
    }
  };

  const startNew = () => {
    formRun.current += 1;
    setTried(null);
    setNotice(null);
    setOpen({ mode: "edit", form: newRequest(real.map((r) => r.number), today, me) });
  };

  const dirty = !!open && open.mode === "edit" && !same(open.form, open.before);
  const sample = !!open && isSampleId(open.form.id);
  const problems = open && tried ? formProblems(open.form, tried === "send", sample ? undefined : open.before) : {};

  /** Leave the open request. A change that is not saved asks first. */
  const leave = (then: () => void) => (dirty && !sample ? setLeaving(() => then) : then());

  /** Read the list and the request `id` again after a write, and show the request. */
  const reopen = async (id: string | null, mode: Open["mode"]) => {
    const fresh = await load();
    const record = id ? (fresh ?? []).find((r) => String(r.id) === id) as Record<string, unknown> | undefined : undefined;
    const form = record ? await readRequest(door, record) : null;
    setSamplesHidden(false);
    setOpen(form ? { mode, form, before: form } : null);
    if (form) setChoice(firstChoice(form, today));
  };

  /**
   * Read the request again just before a write, and compare it with the read of the page. When another member
   * decided it, or changed its items, its quotes or its sums, write nothing: show the request as it is now, and say
   * so. Answers the rows of the list, or null when the write must not go. A new request needs no check.
   *
   * A short window stays open: the write waits for its approval card, and the platform has no stale check for a
   * screen write. So a change in that window can still land under this one.
   */
  const checkFresh = async (): Promise<Row[] | null> => {
    if (!open?.form.id || !open.before) return records ?? [];
    const rows = await load();
    const unread: Notice = lost.current.has(open.form.id) ? { tone: "error", title: `The change to request ${open.form.number} may be saved`, text: READ_FAILED }
      : { tone: "error", title: "The request could not be checked", text: "Nothing is saved. Check the connection, then try again." };
    if (!rows) {
      setNotice(unread);
      return null;
    }
    const record = rows.find((r) => String(r.id) === open.form.id) as Record<string, unknown> | undefined;
    let now: RequestForm | null = null;
    try {
      now = record ? await readRequest(door, record) : null;
    } catch {
      setNotice(unread);
      return null;
    }
    if (changedSince(open.before, now)) {
      setOpen(now ? { mode: "view", form: now, before: now } : null);
      if (now) setChoice(firstChoice(now, today));
      if (now && lost.current.has(open.form.id)) {
        lost.current.delete(open.form.id);
        setNotice({ tone: "error", title: `Check request ${open.form.number}`, text: STORED_NOW });
        return null;
      }
      setNotice({ tone: "error", title: "This request changed. Check it, then try again.",
        text: open.mode === "edit"
          ? "Another member changed or decided it after you opened it. Nothing is saved, and your edits are not kept. Edit it again if it still needs your change."
          : "Another member changed or decided it after you opened it. Nothing is saved." });
      return null;
    }
    return rows;
  };

  const save = async (send: boolean) => {
    if (!open || busy || left <= 0) return;
    setTried(send ? "send" : "save");
    const found = formProblems(open.form, send, sample ? undefined : open.before);
    if (Object.keys(found).length) {
      setNotice({ tone: "error", title: "The request is not saved yet", text: `Fix ${Object.keys(found).length === 1 ? "the field" : "the fields"} marked in red, then try again.` });
      return;
    }
    // A sample saves as a new draft request, with the next real number, in the name of the member. It keeps the
    // title, the team, the date, the reason and the items. It drops the sample quotes: their vendors are made up.
    const form: RequestForm = sample
      ? { ...newRequest(real.map((r) => r.number), today, me), title: open.form.title, team: open.form.team, neededBy: open.form.neededBy,
          reason: open.form.reason, items: open.form.items.map((l) => ({ ...l, id: undefined })), quotes: [] }
      : open.form;
    const plan = savePlan(form, send, today, sample ? undefined : open.before);
    setBusy(true);
    setNotice(null);
    let stored = false;
    try {
      if (!sample && !(await checkFresh())) return;
      // One write: the request, its items and its quotes. On the live app it is one approval.
      const res = await run(plan);
      if (res.unsure) {
        if (sample || (await checkFresh())) setNotice({ tone: "error", title: `Request ${form.number} may not be saved`, text: res.message });
        void load();
        return;
      }
      if (!res.ok) {
        setNotice(notSaved(res.message, `Request ${form.number}`));
        return;
      }
      stored = true;
      await reopen(form.id ?? createdId(res.data), "view");
      setTried(null);
      setNotice(res.edited ? { tone: "error", title: "Check the request", text: FIRST_SAVE_TEXT } : send
        ? { tone: "success", title: `Request ${form.number} is sent for approval`, text: "It waits on the Approvals page." }
        : { tone: "success", title: `Request ${form.number} is saved` });
    } catch {
      if (stored) {
        // The write landed, and only the read after it failed. The editor closes, because a second save would file it twice.
        setOpen(null);
        setNotice({ tone: "success", title: `Request ${form.number} is saved`, text: "The page could not read it again. Open it from the list to check it." });
      } else setNotice({ tone: "error", title: `Request ${form.number} may not be saved`, text: "The connection dropped. Open the list to check, then try again." });
    } finally {
      setBusy(false);
    }
  };

  /** One decision: approve, reject or received. A sample changes on this page only. */
  const decide = async (next: RequestForm, plan: Plan | null, done: Notice) => {
    if (!open || busy) return;
    if (sample) {
      setSamples(sampleSet.map((f) => (f.id === next.id ? next : f)));
      setOpen({ mode: "view", form: next, before: next });
      setNotice({ ...done, text: [done.text, "Nothing is saved, because this is a sample request."].filter(Boolean).join(" ") });
      return;
    }
    if (!plan || left <= 0) return;
    setBusy(true);
    setNotice(null);
    try {
      const rows = await checkFresh();
      if (!rows) return;
      // Another approval since the read may hold this PO number. Then write nothing: the next try takes the next one.
      const given = (plan.args.data as Record<string, unknown> | undefined)?.po_number;
      if (typeof given === "string" && rows.some((r) => r.po_number === given && String(r.id) !== next.id)) {
        setNotice({ tone: "error", title: `PO number ${given} is taken`, text: "Another approval took it a moment ago. Nothing is saved. Approve again for the next number." });
        return;
      }
      const res = await run(plan);
      if (res.unsure) {
        if (await checkFresh()) setNotice({ tone: "error", title: "The decision may not be saved", text: res.message });
        void load();
        return;
      }
      if (!res.ok) {
        setNotice(notSaved(res.message, "The decision"));
        return;
      }
      await reopen(next.id ?? null, "view");
      setNotice(done);
    } catch {
      setNotice({ tone: "error", title: "The decision may not be saved", text: "The connection dropped. Open the list to check, then try again." });
    } finally {
      setBusy(false);
    }
  };

  const by = { name: me?.name || me?.email || "", today };
  const samplePo = () => `PO-SAMPLE-${String(sampleSet.filter((f) => f.poNumber).length + 1).padStart(4, "0")}`;
  const approve = () => {
    if (!open || !choice) return;
    const chosen = open.form.quotes.find((x) => x.key === choice);
    if (!chosen) return;
    const number = sample ? samplePo() : po;
    const next: RequestForm = {
      ...open.form, status: "approved", poNumber: number, vendor: chosen.vendor, amount: paiseOf(chosen.total) ?? 0,
      decidedBy: by.name, decidedOn: today, rejectionReason: "", quotes: open.form.quotes.map((x) => ({ ...x, chosen: x.key === choice })),
    };
    void decide(next, approvePlan(open.form, choice, number, by),
      { tone: "success", title: `Request ${open.form.number} is approved`, text: `Its PO number is ${number}. Send it to ${chosen.vendor}.` });
  };
  const reject = (reason: string) => {
    if (!open) return;
    const next: RequestForm = { ...open.form, status: "rejected", rejectionReason: reason.trim(), decidedBy: by.name, decidedOn: today };
    void decide(next, rejectPlan(open.form, reason, by), { tone: "success", title: `Request ${open.form.number} is rejected`, text: "The requester sees your reason on the request." });
  };
  const received = () => {
    if (!open) return;
    const next: RequestForm = { ...open.form, status: "received", receivedOn: today };
    void decide(next, receivedPlan(open.form, today), { tone: "success", title: `Request ${open.form.number} is marked as received` });
  };

  // ── the header of the app: the page, or the open request and its actions ────
  const editable = !!open && isEditable(open.form.status);
  const actions = !open ? (
    <Button variant="primary" size="sm" icon="Plus" disabled={busy} onClick={startNew}>New request</Button>
  ) : open.mode === "edit" ? (
    <>
      <span role="status" className="hidden text-xs text-muted-foreground @[48rem]:inline">
        {slow ? "Approve the change in the card under the app" : dirty && !sample ? "Not saved yet" : ""}
      </span>
      {sample ? (
        <Button variant="primary" size="sm" icon="Check" loading={busy} disabled={left <= 0} onClick={() => void save(false)}>Save as a new request</Button>
      ) : open.form.status === "submitted" ? (
        <Button variant="primary" size="sm" icon="Check" loading={busy} disabled={left <= 0} onClick={() => void save(true)}>Save changes</Button>
      ) : (
        <>
          <Button variant="secondary" size="sm" disabled={busy || left <= 0} onClick={() => void save(false)}>Save draft</Button>
          <Button variant="primary" size="sm" icon="Send" loading={busy} disabled={left <= 0} onClick={() => void save(true)}>Send for approval</Button>
        </>
      )}
    </>
  ) : editable ? (
    <Button variant="secondary" size="sm" icon="Pencil" disabled={busy} onClick={() => { setTried(null); setOpen({ ...open, mode: "edit" }); }}>Edit</Button>
  ) : null;

  // ── the pieces of each page ────────────────────────────────────────────────
  // At none left a reload is right only after the last write ended: a reload also takes away its card.
  const budgetView = left === 1 || (left <= 0 && !busy) ? (
    <Alert icon="Info">
      <div className="min-w-0">
        <AlertTitle>{left <= 0 ? "This page can send no more changes" : "One more change fits on this page"}</AlertTitle>
        <AlertDescription>
          {left <= 0
            ? "Reload the page to make more changes. A reload drops any edit that is not saved, so note it first."
            : "After the next one, reload the page to go on."}
        </AlertDescription>
      </div>
    </Alert>
  ) : null;

  // New is off while a write runs, so each list says why.
  const busyView = busy ? (
    <p role="status" className="text-xs text-muted-foreground">{slow ? "Approve the change in the card under the app. New is off until then." : "Saving the change"}</p>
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

  const failedView = failed ? (
    <Alert variant="destructive" icon="TriangleAlert">
      <div className="flex min-w-0 flex-1 flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <AlertTitle>The requests did not load</AlertTitle>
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
          <AlertTitle>These are sample requests</AlertTitle>
          <AlertDescription>Open one to compare quotes, approve or reject. Nothing in a sample is saved, and your first request takes their place.</AlertDescription>
        </div>
        <div className="flex shrink-0 gap-2">
          <Button variant="ghost" size="sm" onClick={() => setSamplesHidden(true)}>Hide samples</Button>
        </div>
      </div>
    </Alert>
  ) : null;

  const loading = (
    <div className="flex flex-col gap-4" aria-busy="true" aria-label="Loading the requests">
      <div className="grid grid-cols-2 gap-3 @[64rem]:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-20" />)}</div>
      <Skeleton className="h-9" />
      <Skeleton className="h-64" />
    </div>
  );

  const amountCell = (r: RequestRow) => {
    const spend = expectedSpend(r);
    return spend ? rupees(spend) : "-";
  };
  const amountHint = (r: RequestRow) =>
    r.status === "approved" || r.status === "received" ? (r.poNumber || "Approved")
      : r.lowestQuote ? `Lowest of ${plural(r.quoteCount, "quote", "quotes")}`
        : r.estimate ? "Estimate" : "No price yet";
  const late = (r: RequestRow) => isDueSoon(r, today) && !!r.neededBy && r.neededBy < today;

  /** The requests as a list on a phone, and as a table on a wide page. */
  const listOf = (list: RequestRow[], label: string) => (
    <>
      {/* A phone reads a list of requests. A table of six columns would scroll to the side. */}
      <ul className="flex flex-col divide-y divide-border rounded-xl border border-border bg-card @[64rem]:hidden" aria-label={label}>
        {list.map((row) => (
          <li key={row.id}>
            <button type="button" onClick={() => void openRequest(row)}
              className="flex w-full items-start justify-between gap-3 px-3 py-3 text-left hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring">
              <span className="flex min-w-0 flex-col gap-0.5">
                <span className="text-sm font-medium text-foreground">{row.title || "No title yet"}</span>
                <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
                  {[row.number, row.requestedBy].filter(Boolean).join(" · ")}
                  {row.sample ? <Badge variant="outline">Sample</Badge> : null}
                </span>
                <span className={late(row) ? "text-xs text-destructive" : "text-xs text-muted-foreground"}>{neededText(row.neededBy, row.status, today)}</span>
              </span>
              <span className="flex shrink-0 flex-col items-end gap-1">
                <span className="text-sm font-medium tabular-nums text-foreground">{amountCell(row)}</span>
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
          onRowClick={(row) => void openRequest(row as unknown as RequestRow)}
          columns={[
            {
              key: "title", header: "Request", minWidth: "14rem",
              cell: ({ row }: { row: RequestRow }) => (
                <span className="flex min-w-0 flex-col gap-0.5">
                  {/* The title is the keyboard way into the row: the click of a table row reaches no key. It wraps, so the
                      table fits a narrow frame. */}
                  <button type="button" onClick={(e) => { e.stopPropagation(); void openRequest(row); }}
                    className="rounded-sm text-left font-medium text-foreground hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
                    {row.title || "No title yet"}
                  </button>
                  <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
                    {[row.number, row.requestedBy, row.team].filter(Boolean).join(" · ")}
                    {row.sample ? <Badge variant="outline">Sample</Badge> : null}
                  </span>
                </span>
              ),
            },
            {
              key: "neededBy", header: "Needed by", nowrap: true,
              cell: ({ row }: { row: RequestRow }) => (late(row)
                ? <span className="text-destructive">{neededText(row.neededBy, row.status, today)}</span>
                : dayText(row.neededBy) || "-"),
            },
            { key: "status", header: "Status", nowrap: true, cell: ({ row }: { row: RequestRow }) => <Badge variant={statusOf(row.status).badge}>{statusOf(row.status).label}</Badge> },
            {
              key: "amount", header: "Amount", align: "right", nowrap: true,
              cell: ({ row }: { row: RequestRow }) => (
                <span className="flex flex-col items-end">
                  <span className="tabular-nums text-foreground">{amountCell(row)}</span>
                  <span className="text-xs text-muted-foreground">{amountHint(row)}</span>
                </span>
              ),
            },
          ]}
          data={list as unknown as Row[]}
        />
      </div>
    </>
  );

  const tiles = (
    <div className="grid grid-cols-2 gap-3 @[64rem]:grid-cols-4">
      <StatTile label="To approve" icon="Hourglass" value={compact(summary.waitingSpend)}
        hint={summary.waitingCount ? plural(summary.waitingCount, "request waits", "requests wait") : "Nothing waits"} />
      <StatTile label="Approved" icon="BadgeCheck" value={compact(summary.approvedSpend)}
        hint={`${plural(summary.approvedCount, "request", "requests")} this month`} />
      <StatTile label="Due in 7 days" icon="CalendarClock" value={summary.dueSoon}
        hint={summary.late ? `${summary.late} late` : "Not received yet"} good={summary.late ? false : undefined} />
      <StatTile label="Drafts" icon="FilePen" value={summary.drafts} hint="Not sent yet" />
    </div>
  );

  const requestsPage = records === null ? loading : (
    <div className="flex flex-col gap-4">
      {budgetView}
      {noticeView}
      {busyView}
      {failedView}
      {sampleBanner}
      {rows.length === 0 ? (
        failed ? null : (
          <EmptyState
            icon="ShoppingCart"
            title="No purchase requests yet"
            description="Raise a request for what your team needs to buy. Add the vendor quotes, and send it for approval."
            action={
              <div className="flex flex-wrap justify-center gap-2">
                <Button variant="ghost" size="sm" onClick={() => setSamplesHidden(false)}>Show the samples</Button>
                <Button variant="primary" size="sm" icon="Plus" disabled={busy} onClick={startNew}>New request</Button>
              </div>
            }
          />
        )
      ) : (
        <>
          {tiles}
          <FilterBar
            search={q}
            onSearchChange={setQ}
            searchPlaceholder="Search requests"
            filters={[
              ...(myEmail ? [{ id: "mine", label: "Mine", active: mineOnly, count: rows.filter(isMine).length }] : []),
              ...STATUSES.map((s) => ({ id: s.id, label: s.label, active: status === s.id, count: rows.filter((r) => r.status === s.id).length })),
            ]}
            onFilterToggle={(id) => (id === "mine" ? setMineOnly((m) => !m) : setStatus((cur) => (cur === id ? null : id)))}
            sort={{
              options: [{ id: "newest", label: "Newest first" }, { id: "needed", label: "Needed soonest" }, { id: "amount", label: "Largest amount" }],
              value: sort, onChange: setSort,
            }}
          />
          {shown.length === 0 ? (
            <EmptyState icon="SearchX" title="No request matches" description="Change the search or the filters."
              action={<Button variant="secondary" size="sm" onClick={() => { setQ(""); setStatus(null); setMineOnly(false); }}>Clear the filters</Button>} />
          ) : listOf(shown, "Purchase requests")}
        </>
      )}
    </div>
  );

  const approvalsPage = records === null ? loading : (
    <div className="flex flex-col gap-4">
      {budgetView}
      {noticeView}
      {busyView}
      {failedView}
      {sampleBanner}
      {waiting.length === 0 ? (
        failed ? null : (
          <EmptyState icon="Inbox" title="Nothing waits for approval"
            description="A request shows here when somebody sends it for approval. The one needed soonest comes first."
            action={<Button variant="secondary" size="sm" icon="Plus" disabled={busy} onClick={startNew}>New request</Button>} />
        )
      ) : (
        <>
          <p className="text-sm text-muted-foreground">
            {plural(waiting.length, "request waits", "requests wait")} for a decision, worth {rupees(summary.waitingSpend)} at the lowest quotes.
            Open one to compare its quotes and approve or reject it.
          </p>
          {listOf(waiting, "Requests that wait for approval")}
        </>
      )}
    </div>
  );

  const vendors = useMemo(() => {
    const by = new Map<string, Vendor>();
    const add = (name: string, total: number, chosen: boolean, isSample: boolean) => {
      const key = name.trim().toLowerCase();
      if (!key) return;
      const v = by.get(key) ?? { name: name.trim(), quotes: 0, won: 0, wonValue: 0, sample: isSample };
      v.quotes += 1;
      if (chosen) {
        v.won += 1;
        v.wonValue += total;
      }
      by.set(key, v);
    };
    if (showSamples) {
      for (const f of sampleSet) for (const x of f.quotes) add(x.vendor, paiseOf(x.total) ?? 0, x.chosen, true);
    } else {
      for (const r of quoteRecords as Record<string, unknown>[]) {
        if (r.removed === true) continue;
        const total = r.total && typeof (r.total as { minor?: unknown }).minor === "number" ? (r.total as { minor: number }).minor : 0;
        add(typeof r.vendor === "string" ? r.vendor : "", total, r.chosen === true, false);
      }
    }
    return [...by.values()].sort((a, b) => b.wonValue - a.wonValue || b.quotes - a.quotes || a.name.localeCompare(b.name));
  }, [showSamples, sampleSet, quoteRecords]);

  const vendorsPage = records === null ? loading : (
    <div className="flex flex-col gap-4">
      {busyView}
      {failedView}
      {sampleBanner}
      {vendors.length === 0 ? (
        failed ? null : (
          <EmptyState icon="Store" title="No vendors yet"
            description="A vendor shows here after its first quote, with how often it won and for how much."
            action={<Button variant="primary" size="sm" icon="Plus" disabled={busy} onClick={startNew}>New request</Button>} />
        )
      ) : (
        <>
          <ul className="flex flex-col divide-y divide-border rounded-xl border border-border bg-card @[64rem]:hidden" aria-label="Vendors">
            {vendors.map((v) => (
              <li key={v.name} className="flex items-start justify-between gap-3 px-3 py-3">
                <span className="flex min-w-0 flex-col gap-0.5">
                  <span className="flex items-center gap-2">
                    <span className="truncate text-sm font-medium text-foreground">{v.name}</span>
                    {v.sample ? <Badge variant="outline">Sample</Badge> : null}
                  </span>
                  <span className="text-xs text-muted-foreground">{plural(v.quotes, "quote", "quotes")} · {v.won ? `won ${v.won}` : "none won yet"}</span>
                </span>
                <span className="shrink-0 text-sm font-medium tabular-nums text-foreground">{v.wonValue ? rupees(v.wonValue) : "-"}</span>
              </li>
            ))}
          </ul>
          <div className="hidden @[64rem]:block">
            <DataTable
              pageSize={12}
              filterable
              searchPlaceholder="Search vendors"
              columns={[
                {
                  key: "name", header: "Vendor",
                  cell: ({ row }: { row: Vendor }) => (
                    <span className="inline-flex items-center gap-2 text-foreground">
                      {row.name}
                      {row.sample ? <Badge variant="outline">Sample</Badge> : null}
                    </span>
                  ),
                },
                { key: "quotes", header: "Quotes given", align: "right" },
                { key: "won", header: "Won", align: "right" },
                { key: "wonValue", header: "Value won", align: "right", nowrap: true, cell: ({ row }: { row: Vendor }) => (row.wonValue ? rupees(row.wonValue) : "-") },
              ]}
              data={vendors as unknown as Row[]}
            />
          </div>
        </>
      )}
    </div>
  );

  const requestPage = open ? (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Button variant="ghost" size="sm" icon="ArrowLeft"
          onClick={() => leave(() => (open.mode === "edit" && open.form.id && !sample
            ? setOpen({ mode: "view", form: open.before ?? open.form, before: open.before })
            : (setOpen(null), setNotice(null))))}>
          {open.mode === "edit" && open.form.id ? "Back to the request" : page === "approvals" ? "All approvals" : "All requests"}
        </Button>
        {/* The header says it for the editor on a wide page. The view has no such line there. */}
        <span className={open.mode === "edit" ? "text-xs text-muted-foreground @[48rem]:hidden" : "text-xs text-muted-foreground"} role="status">
          {slow ? "Approve the change in the card under the app" : busy && open.mode === "view" ? "Saving the change" : ""}
        </span>
      </div>
      {leaving ? (
        <Alert icon="TriangleAlert">
          <div className="flex min-w-0 flex-1 flex-col gap-2 @[48rem]:flex-row @[48rem]:items-center @[48rem]:justify-between">
            <div className="min-w-0">
              <AlertTitle>Leave without saving?</AlertTitle>
              <AlertDescription>The changes to request {open.form.number} are not saved, and they are lost when you leave.</AlertDescription>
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
        <RequestEditor form={open.form} busy={busy} sample={sample} problems={problems} today={today} onChange={(form) => setOpen({ ...open, form })} />
      ) : (
        <RequestView form={open.form} sample={sample} today={today} choice={choice} onChoose={setChoice}
          nextPo={sample ? samplePo() : po} mine={isMine(open.form)} busy={busy} canWrite={sample || left > 0}
          onApprove={approve} onReject={reject} onReceived={received} />
      )}
    </div>
  ) : null;

  return (
    <AppShell
      title="Purchase requests"
      nav={[
        { id: "requests", label: "Requests", icon: "ShoppingCart", meta: real.length ? String(real.length) : undefined },
        { id: "approvals", label: "Approvals", icon: "Inbox", meta: waiting.length ? String(waiting.length) : undefined },
        { id: "vendors", label: "Vendors", icon: "Store" },
      ]}
      active={page}
      onNavigate={(id) => leave(() => { setOpen(null); setNotice(null); setPage(id); })}
      pageTitle={open ? (open.form.id && !sample ? open.form.number : sample ? `${open.form.number} (sample)` : "New request") : undefined}
      actions={actions}
    >
      {() => (open ? requestPage : page === "approvals" ? approvalsPage : page === "vendors" ? vendorsPage : requestsPage)}
    </AppShell>
  );
}
