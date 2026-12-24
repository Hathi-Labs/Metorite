import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  Alert, AlertDescription, AlertTitle, AppShell, Badge, Button, DataTable, EmptyState, FilterBar, Skeleton, StatTile, formatMoney,
  useChangesLeft, useMe,
} from "@cc/ui/blocks";
import type { Row, StudioDataDoor } from "@cc/ui/blocks";

import {
  createdId, formProblems, linesOf, newQuote, quoteFormOf, quoteRowOf, sameStored, savePlan, type QuoteForm, type QuoteRow,
} from "./data";
import { FIRST_SAVE_TEXT, READ_FAILED, STORED_NOW, sendOnce, type LostWrites } from "./lost";
import { QuoteDocument } from "./document";
import { QuoteEditor, rupees } from "./editor";
import { STATUSES, dayText, isExpired, isoDay, statusOf } from "./quote";
import { isSampleId, sampleForm, sampleRows } from "./samples";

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

/** The lines of one saved quote, in their order. */
async function readLines(door: StudioDataDoor, quoteId: string) {
  const rows = await readAll(door, "object:quote_line.list", { filter: [{ field: "quote", op: "eq", value: quoteId }] });
  return linesOf(rows as Record<string, unknown>[]);
}

/** What is open: one quote, in the editor or as the document the customer reads. */
type Open = { mode: "edit" | "view"; form: QuoteForm; before?: QuoteForm };

type Customer = { name: string; company: string; quotes: number; quoted: number; won: number; last: string; sample: boolean };

const compact = (paise: number) => formatMoney({ minor: paise, currency: "INR" });
const same = (a?: QuoteForm, b?: QuoteForm) => JSON.stringify(a) === JSON.stringify(b);
const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

/** The result of the last action, shown at the top of the page. A screen sits in a frame as tall as its content, so a
 * toast or a dialog of the frame can draw out of sight: each result and each question stays in the page. */
type Notice = { tone: "success" | "error"; title: string; text?: string };

/** The words of a write that did not land, with the next step. */
function notSaved(message: string | undefined, what: string): Notice {
  const declined = !!message && /declined/i.test(message);
  return declined
    ? { tone: "error", title: `${what} is not saved`, text: "You declined the change. Save again when you are ready." }
    : { tone: "error", title: `${what} is not saved`, text: `${message ?? "The change did not go through."} Try again.` };
}

export default function Screen({ door }: { door: StudioDataDoor }) {
  const me = useMe();
  const today = isoDay(new Date());

  const [records, setRecords] = useState<Row[] | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [page, setPage] = useState("quotes");
  const [open, setOpen] = useState<Open | null>(null);
  const [tried, setTried] = useState(false);
  const [saving, setSaving] = useState(false);
  const [samplesHidden, setSamplesHidden] = useState(false);
  const [leaving, setLeaving] = useState<null | (() => void)>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  // The page counts the changes, and the app only asks. `slow` is true while an approval card waits.
  const { left, card: slow } = useChangesLeft(door, saving);
  // The writes whose answer was lost. The next save of the same form looks for its own before it sends anything (`lost.ts`).
  const lost = useRef<LostWrites>(new Map());
  // The number of the last form or record that the member opened, so a lost write never counts for another one.
  const formRun = useRef(0);
  // A quote names no author, so each text of its head must match.
  const run = (action: string, args: Record<string, unknown>) => sendOnce(door, lost.current, String(args.id ?? `${sample ? "copy" : "new"}-${formRun.current}`), { action, args },
    ["number", "customer", "company", "email", "phone", "issued_on", "valid_until", "address", "terms"],
    (records ?? []).map((r) => String(r.id)));
  const [q, setQ] = useState("");
  const [status, setStatus] = useState<string | null>(null);
  const [sort, setSort] = useState("issued");

  const load = useCallback(async () => {
    try {
      setRecords(await readAll(door, "object:quote.list"));
      setFailed(null);
    } catch (e) {
      setFailed(e instanceof Error && e.message ? e.message : "The quotes did not load.");
      setRecords((r) => r ?? []);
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
  const real = useMemo(() => (records ?? []).map((r) => quoteRowOf(r as Record<string, unknown>)), [records]);
  const showSamples = records !== null && !failed && real.length === 0 && !samplesHidden;
  const rows = useMemo(() => (showSamples ? sampleRows(today) : real), [showSamples, real, today]);

  const shown = useMemo(() => {
    const text = q.trim().toLowerCase();
    const list = rows.filter((r) => (!status || r.status === status)
      && (!text || `${r.number} ${r.customer} ${r.company} ${r.email}`.toLowerCase().includes(text)));
    return [...list].sort((a, b) =>
      sort === "total" ? b.total - a.total : sort === "customer" ? a.customer.localeCompare(b.customer) : b.issuedOn.localeCompare(a.issuedOn));
  }, [rows, q, status, sort]);

  // ── open, save, mark as sent, delete and leave ─────────────────────────────
  const openQuote = async (row: QuoteRow, mode: Open["mode"] = "edit") => {
    // The end of a save shows its own record, so no other one opens until then.
    if (saving) {
      setNotice({ tone: "error", title: "A change is still on its way", text: slow ? "Approve the change in the card under the app first." : "Open the quote when the change ends." });
      return;
    }
    setTried(false);
    formRun.current += 1;
    const at = formRun.current;
    if (isSampleId(row.id)) {
      const form = sampleForm(row.id, today);
      if (form) setOpen({ mode, form, before: form });
      return;
    }
    const record = (records ?? []).find((r) => String(r.id) === row.id) as Record<string, unknown> | undefined;
    if (!record) return;
    try {
      const form = quoteFormOf(record, await readLines(door, row.id));
      // Another quote or a new one is open by now, so a late answer replaces nothing.
      if (at !== formRun.current) return;
      if (!failed) lost.current.delete(row.id);
      setOpen({ mode, form, before: form });
    } catch {
      if (at === formRun.current) setNotice({ tone: "error", title: "The quote did not open", text: "Its lines did not load. Check the connection, then try again." });
    }
  };

  const startNew = () => {
    formRun.current += 1;
    setTried(false);
    setNotice(null);
    setOpen({ mode: "edit", form: newQuote(real.map((r) => r.number), today) });
  };

  const dirty = !!open && !same(open.form, open.before);
  const sample = !!open && isSampleId(open.form.id);
  const problems = open && tried ? formProblems(open.form) : {};

  /** Leave the open quote. A change that is not saved asks first. */
  const leave = (then: () => void) => (dirty && !sample ? setLeaving(() => then) : then());

  /**
   * After a lost answer of a saved quote: read the quote again. When it is not as the page read it, the change landed,
   * so show the quote as it is stored. A second save of the same new lines would add them twice. Answers true when it showed it.
   */
  const landed = async (): Promise<boolean> => {
    if (!open?.form.id || !open.before || !lost.current.has(open.form.id)) return false;
    const id = open.form.id;
    const fresh = await readAll(door, "object:quote.list");
    const record = fresh.find((r) => String(r.id) === id) as Record<string, unknown> | undefined;
    const now = record ? quoteFormOf(record, await readLines(door, id)) : null;
    if (now && sameStored(now, open.before)) return false;
    lost.current.delete(open.form.id);
    setRecords(fresh);
    setOpen(now ? { ...open, form: now, before: now } : null);
    setNotice(now ? { tone: "error", title: `Check quote ${open.form.number}`, text: STORED_NOW }
      : { tone: "error", title: `Quote ${open.form.number} is not in the app any more`, text: "Nothing more is saved. Another member can have deleted it." });
    return true;
  };

  const save = async () => {
    if (!open || saving || left <= 0) return;
    setTried(true);
    const found = formProblems(open.form, sample ? undefined : open.before);
    if (Object.keys(found).length) {
      setNotice({ tone: "error", title: "The quote is not saved yet", text: `Fix ${Object.keys(found).length === 1 ? "the field" : "the fields"} marked in red, then save again.` });
      return;
    }
    // A sample saves as a new quote, with the next real number.
    const form: QuoteForm = sample
      ? { ...open.form, id: undefined, number: newQuote(real.map((r) => r.number), today).number,
          lines: open.form.lines.map((l) => ({ ...l, id: undefined })) }
      : open.form;
    const plan = savePlan(form, sample ? undefined : open.before);
    setSaving(true);
    setNotice(null);
    let stored = false;
    try {
      if (!sample && (await landed())) return;
      // One write: the quote and each new, changed or removed line. On the live app it is one approval.
      const res = await run(plan.action, plan.args);
      if (res.unsure) {
        if (sample || !(await landed())) setNotice({ tone: "error", title: `Quote ${form.number} may not be saved`, text: res.message });
        void load();
        return;
      }
      if (!res.ok) {
        setNotice(notSaved(res.message, `Quote ${form.number}`));
        return;
      }
      stored = true;
      const id = form.id ?? createdId(res.data);
      const fresh = await readAll(door, "object:quote.list");
      const record = fresh.find((r) => String(r.id) === id) as Record<string, unknown> | undefined;
      const saved = id && record ? quoteFormOf(record, await readLines(door, id)) : null;
      setRecords(fresh);
      setSamplesHidden(false);
      setOpen(saved ? { mode: open.mode, form: saved, before: saved } : null);
      setTried(false);
      setNotice(res.edited ? { tone: "error", title: "Check the quote", text: FIRST_SAVE_TEXT } : { tone: "success", title: `Quote ${form.number} is saved` });
    } catch {
      if (stored) {
        // The write landed, and only the read after it failed. The editor closes, because a second save would store it twice.
        setOpen(null);
        setNotice({ tone: "success", title: `Quote ${form.number} is saved`, text: "The page could not read it again. Open it from the list to check it." });
      } else setNotice({ tone: "error", title: `Quote ${form.number} may not be saved`, text: "The connection dropped. Open the list to check, then try again." });
    } finally {
      setSaving(false);
    }
  };

  const markSent = async () => {
    if (!open?.form.id || saving || left <= 0) return;
    const form = { ...open.form, status: "sent" as const };
    setSaving(true);
    setNotice(null);
    try {
      const res = await run("object:quote.update", { id: form.id, data: { status: "sent" } });
      if (res.unsure) {
        if (!(await landed())) setNotice({ tone: "error", title: "The sent mark may not be saved", text: res.message });
        void load();
        return;
      }
      if (!res.ok) {
        setNotice(notSaved(res.message, "The sent mark"));
        return;
      }
      setNotice({ tone: "success", title: `Quote ${form.number} is marked as sent` });
      setOpen({ ...open, form, before: form });
      await load();
    } catch {
      setNotice(lost.current.has(form.id as string) ? { tone: "error", title: "The sent mark may be saved", text: READ_FAILED }
        : { tone: "error", title: "The list did not load again", text: "Check the connection, then try again." });
    } finally {
      setSaving(false);
    }
  };

  // ── the header of the app: the page, or the open quote and its actions ──────
  const actions = !open ? (
    <Button variant="primary" size="sm" icon="Plus" disabled={saving} onClick={startNew}>New quote</Button>
  ) : open.mode === "edit" ? (
    <>
      <span role="status" className="hidden text-xs text-muted-foreground @[48rem]:inline">
        {slow ? "Approve the change in the card under the app" : dirty && !sample ? "Not saved yet" : ""}
      </span>
      <Button variant="secondary" size="sm" icon="Eye" onClick={() => setOpen({ ...open, mode: "view" })}>Preview</Button>
      <Button variant="primary" size="sm" icon="Check" loading={saving} disabled={left <= 0} onClick={() => void save()}>
        {sample ? "Save as a new quote" : open.form.id ? "Save changes" : "Save quote"}
      </Button>
    </>
  ) : (
    <>
      <Button variant={open.form.status === "draft" && !sample && open.form.id && !dirty ? "secondary" : "primary"} size="sm" icon="Pencil" disabled={saving}
        onClick={() => setOpen({ ...open, mode: "edit" })}>
        Edit
      </Button>
      {!sample && open.form.id && open.form.status === "draft" && !dirty ? (
        <>
          <Button variant="primary" size="sm" icon="Send" loading={saving} disabled={left <= 0} onClick={() => void markSent()}>Mark as sent</Button>
        </>
      ) : null}
    </>
  );

  // ── the pages ──────────────────────────────────────────────────────────────
  // At none left a reload is right only after the last write ended: a reload also takes away its card.
  const budgetView = left === 1 || (left <= 0 && !saving) ? (
    <Alert icon="Info">
      <div className="min-w-0">
        <AlertTitle>{left <= 0 ? "This page can send no more changes" : "One more change fits on this page"}</AlertTitle>
        <AlertDescription>
          {left <= 0
            ? "Reload the page to make more changes. A reload drops any edit that is not saved, so note it first."
            : "After the next save, reload the page to go on."}
        </AlertDescription>
      </div>
    </Alert>
  ) : null;

  // New is off while a write runs, so each list says why.
  const busyView = saving ? (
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

  const sampleBanner = showSamples ? (
    <Alert icon="Sparkles">
      <div className="flex min-w-0 flex-1 flex-col gap-2 @[48rem]:flex-row @[48rem]:items-center @[48rem]:justify-between">
        <div className="min-w-0">
          <AlertTitle>These are sample quotes</AlertTitle>
          <AlertDescription>Open one to see how a quote works. Nothing in a sample is saved, and your first quote takes their place.</AlertDescription>
        </div>
        <div className="flex shrink-0 gap-2">
          <Button variant="ghost" size="sm" onClick={() => setSamplesHidden(true)}>Hide samples</Button>
        </div>
      </div>
    </Alert>
  ) : null;

  const won = rows.filter((r) => r.status === "accepted");
  const decided = rows.filter((r) => r.status === "accepted" || r.status === "declined").length;
  const waiting = rows.filter((r) => r.status === "sent");

  const quotesPage = records === null ? (
    <div className="flex flex-col gap-4" aria-busy="true" aria-label="Loading the quotes">
      <div className="grid grid-cols-2 gap-3 @[64rem]:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-20" />)}</div>
      <Skeleton className="h-9" />
      <Skeleton className="h-64" />
    </div>
  ) : (
    <div className="flex flex-col gap-4">
      {budgetView}
      {noticeView}
      {busyView}
      {failed ? (
        <Alert variant="destructive" icon="TriangleAlert">
          <div className="flex min-w-0 flex-1 flex-wrap items-center justify-between gap-2">
            <div className="min-w-0">
              <AlertTitle>The quotes did not load</AlertTitle>
              <AlertDescription>{failed} Check the connection, then try again.</AlertDescription>
            </div>
            <Button variant="secondary" size="sm" icon="RotateCw" onClick={() => void load()}>Try again</Button>
          </div>
        </Alert>
      ) : null}
      {sampleBanner}
      {rows.length === 0 ? (
        failed ? null : (
          <EmptyState
            icon="FileText"
            title="No quotes yet"
            description="Each quote you make shows here with its customer, its status and its total."
            action={
              <div className="flex flex-wrap justify-center gap-2">
                <Button variant="ghost" size="sm" onClick={() => setSamplesHidden(false)}>Show the samples</Button>
                <Button variant="primary" size="sm" icon="Plus" disabled={saving} onClick={startNew}>New quote</Button>
              </div>
            }
          />
        )
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 @[64rem]:grid-cols-4">
            <StatTile label="Sent" icon="Send" value={compact(waiting.reduce((s, r) => s + r.total, 0))}
              hint={plural(waiting.length, "quote waits for a reply", "quotes wait for a reply")} />
            <StatTile label="Won" icon="Trophy" value={compact(won.reduce((s, r) => s + r.total, 0))}
              hint={plural(won.length, "quote accepted", "quotes accepted")} />
            <StatTile label="Win rate" icon="Target" value={decided ? `${Math.round((won.length / decided) * 100)}%` : "-"}
              hint={decided ? `Of ${plural(decided, "decided quote", "decided quotes")}` : "No quote is decided yet"} />
            <StatTile label="Drafts" icon="FilePen" value={rows.filter((r) => r.status === "draft").length} hint="Not sent yet" />
          </div>
          <FilterBar
            search={q}
            onSearchChange={setQ}
            searchPlaceholder="Search quotes"
            filters={STATUSES.map((s) => ({ id: s.id, label: s.label, active: status === s.id, count: rows.filter((r) => r.status === s.id).length }))}
            onFilterToggle={(id) => setStatus((cur) => (cur === id ? null : id))}
            sort={{ options: [{ id: "issued", label: "Newest first" }, { id: "total", label: "Largest total" }, { id: "customer", label: "Customer, A to Z" }], value: sort, onChange: setSort }}
          />
          {shown.length === 0 ? (
            <EmptyState icon="SearchX" title="No quote matches" description="Change the search or the status filter."
              action={<Button variant="secondary" size="sm" onClick={() => { setQ(""); setStatus(null); }}>Clear the filters</Button>} />
          ) : (
            <>
            {/* A phone reads a list of quotes. A table of six columns would scroll to the side. */}
            <ul className="flex flex-col divide-y divide-border rounded-xl border border-border bg-card @[64rem]:hidden" aria-label="Quotes">
              {shown.map((row) => (
                <li key={row.id}>
                  <button type="button" onClick={() => void openQuote(row)}
                    className="flex w-full items-start justify-between gap-3 px-3 py-3 text-left hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring">
                    <span className="flex min-w-0 flex-col gap-0.5">
                      <span className="flex items-center gap-2">
                        <span className="truncate text-sm font-medium text-foreground">{row.customer || "No customer yet"}</span>
                        {row.sample ? <Badge variant="outline">Sample</Badge> : null}
                      </span>
                      <span className="truncate text-xs text-muted-foreground">{row.number}{row.company ? ` · ${row.company}` : ""}</span>
                      <span className="text-xs text-muted-foreground">
                        {isExpired(row.status, row.validUntil, today) ? `Expired ${dayText(row.validUntil)}` : `Valid until ${dayText(row.validUntil) || "-"}`}
                      </span>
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
              onRowClick={(row) => void openQuote(row as unknown as QuoteRow)}
              columns={[
                {
                  key: "number", header: "Quote", nowrap: true,
                  cell: ({ row }: { row: QuoteRow }) => (
                    <span className="inline-flex items-center gap-2">
                      {/* The number is the keyboard way into the row: the click of a table row reaches no key. */}
                      <button type="button" onClick={(e) => { e.stopPropagation(); void openQuote(row); }}
                        className="rounded-sm font-medium text-foreground hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
                        {row.number}
                      </button>
                      {row.sample ? <Badge variant="outline">Sample</Badge> : null}
                    </span>
                  ),
                },
                {
                  key: "customer", header: "Customer",
                  cell: ({ row }: { row: QuoteRow }) => (
                    <span className="flex min-w-0 flex-col">
                      <span className="truncate text-foreground">{row.customer}</span>
                      {row.company ? <span className="truncate text-xs text-muted-foreground">{row.company}</span> : null}
                    </span>
                  ),
                },
                { key: "issuedOn", header: "Issued", nowrap: true, cell: ({ row }: { row: QuoteRow }) => dayText(row.issuedOn) || "-" },
                {
                  key: "validUntil", header: "Valid until", nowrap: true,
                  cell: ({ row }: { row: QuoteRow }) => (isExpired(row.status, row.validUntil, today)
                    ? <span className="text-destructive">Expired {dayText(row.validUntil)}</span>
                    : dayText(row.validUntil) || "-"),
                },
                {
                  key: "status", header: "Status",
                  cell: ({ row }: { row: QuoteRow }) => <Badge variant={statusOf(row.status).badge}>{statusOf(row.status).label}</Badge>,
                },
                { key: "total", header: "Total", align: "right", nowrap: true, cell: ({ row }: { row: QuoteRow }) => rupees(row.total) },
              ]}
              data={shown as unknown as Row[]}
            />
            </div>
            </>
          )}
        </>
      )}
    </div>
  );

  const customers = useMemo(() => {
    const by = new Map<string, Customer>();
    for (const r of rows) {
      const key = `${r.customer.trim().toLowerCase()}|${r.company.trim().toLowerCase()}`;
      const c = by.get(key) ?? { name: r.customer, company: r.company, quotes: 0, quoted: 0, won: 0, last: "", sample: !!r.sample };
      c.quotes += 1;
      c.quoted += r.total;
      if (r.status === "accepted") c.won += r.total;
      if (r.issuedOn > c.last) c.last = r.issuedOn;
      by.set(key, c);
    }
    return [...by.values()].sort((a, b) => b.quoted - a.quoted);
  }, [rows]);

  const customersPage = (
    <div className="flex flex-col gap-4">
      {busyView}
      {sampleBanner}
      {customers.length === 0 ? (
        <EmptyState icon="Users" title="No customers yet" description="A customer shows here with the total of their quotes, after their first quote."
          action={<Button variant="primary" size="sm" icon="Plus" disabled={saving} onClick={startNew}>New quote</Button>} />
      ) : (
        <>
        <ul className="flex flex-col divide-y divide-border rounded-xl border border-border bg-card @[64rem]:hidden" aria-label="Customers">
          {customers.map((c) => (
            <li key={`${c.name}|${c.company}`}>
              <button type="button" onClick={() => { setQ(c.name); setStatus(null); setPage("quotes"); }}
                className="flex w-full items-start justify-between gap-3 px-3 py-3 text-left hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring">
                <span className="flex min-w-0 flex-col gap-0.5">
                  <span className="flex items-center gap-2">
                    <span className="truncate text-sm font-medium text-foreground">{c.name}</span>
                    {c.sample ? <Badge variant="outline">Sample</Badge> : null}
                  </span>
                  <span className="truncate text-xs text-muted-foreground">{c.company || "No company"} · {plural(c.quotes, "quote", "quotes")}</span>
                </span>
                <span className="flex shrink-0 flex-col items-end gap-0.5 text-right">
                  <span className="text-sm font-medium tabular-nums text-foreground">{rupees(c.quoted)}</span>
                  <span className="text-xs text-muted-foreground">{c.won ? `Won ${rupees(c.won)}` : "Nothing won yet"}</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
        <div className="hidden @[64rem]:block">
        <DataTable
          pageSize={12}
          filterable
          searchPlaceholder="Search customers"
          onRowClick={(row) => { setQ(String(row.name)); setStatus(null); setPage("quotes"); }}
          columns={[
            {
              key: "name", header: "Customer",
              cell: ({ row }: { row: Customer }) => (
                <span className="flex min-w-0 flex-col">
                  <span className="inline-flex items-center gap-2 truncate text-foreground">
                    {/* The keyboard way into the row: the click of a table row reaches no key. */}
                    <button type="button" className="rounded-sm text-left text-foreground hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      onClick={(e) => { e.stopPropagation(); setQ(row.name); setStatus(null); setPage("quotes"); }}>
                      {row.name}
                    </button>
                    {row.sample ? <Badge variant="outline">Sample</Badge> : null}
                  </span>
                  {row.company ? <span className="truncate text-xs text-muted-foreground">{row.company}</span> : null}
                </span>
              ),
            },
            { key: "quotes", header: "Quotes", align: "right" },
            { key: "quoted", header: "Quoted", align: "right", nowrap: true, cell: ({ row }: { row: Customer }) => rupees(row.quoted) },
            { key: "won", header: "Won", align: "right", nowrap: true, cell: ({ row }: { row: Customer }) => (row.won ? rupees(row.won) : "-") },
            { key: "last", header: "Last quote", nowrap: true, cell: ({ row }: { row: Customer }) => dayText(row.last) || "-" },
          ]}
          data={customers as unknown as Row[]}
        />
        </div>
        </>
      )}
    </div>
  );

  const quoteView = open ? (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Button variant="ghost" size="sm" icon="ArrowLeft" onClick={() => leave(() => { setOpen(null); setNotice(null); })}>All quotes</Button>
        {/* The header says it for the editor on a wide page. The view has no such line there. */}
        <span className={open.mode === "edit" ? "text-xs text-muted-foreground @[48rem]:hidden" : "text-xs text-muted-foreground"} role="status">
          {slow ? "Approve the change in the card under the app" : saving && open.mode === "view" ? "Saving the change" : ""}
        </span>
      </div>
      {leaving ? (
        <Alert icon="TriangleAlert">
          <div className="flex min-w-0 flex-1 flex-col gap-2 @[48rem]:flex-row @[48rem]:items-center @[48rem]:justify-between">
            <div className="min-w-0">
              <AlertTitle>Leave without saving?</AlertTitle>
              <AlertDescription>The changes to quote {open.form.number} are not saved, and they are lost when you leave.</AlertDescription>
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
        <QuoteEditor form={open.form} busy={saving} sample={sample} problems={problems} onChange={(form) => setOpen({ ...open, form })} />
      ) : (
        <QuoteDocument form={open.form} preparedBy={me?.name || me?.email || ""} />
      )}
    </div>
  ) : null;

  return (
    <>
      <AppShell
        title="Quote builder"
        nav={[
          { id: "quotes", label: "Quotes", icon: "FileText", meta: real.length ? String(real.length) : undefined },
          { id: "customers", label: "Customers", icon: "Users" },
        ]}
        active={page}
        onNavigate={(id) => leave(() => { setOpen(null); setPage(id); })}
        pageTitle={open ? `${open.form.number}${sample ? " (sample)" : ""}` : undefined}
        actions={actions}
      >
        {() => (open ? quoteView : page === "customers" ? customersPage : quotesPage)}
      </AppShell>

    </>
  );
}
