/**
 * The "Purchase requests" fixture of the studio kit (STU-CF-R1 KIT2, task 5547). No page of the app
 * draws it. It is a small app of the kind that a member asks Studio for: a board of request stages,
 * a table with view tabs, a filter bar and a record panel, and a dashboard with tiles, two charts
 * and a month of delivery dates. It imports `react` and `@cc/ui/blocks`, as a screen of a member
 * must. `e2e/studio-kit-patterns.spec.ts` draws it in the locked frame, drives it and takes the
 * captures of the visual review.
 */
import { useMemo, useState } from "react";

import {
  AppShell, AreaChartCard, BarChartCard, Button, CalendarMonth, DataTable, DonutChartCard, FilterBar, Input, KanbanBoard,
  PageHeader, RecordPanel, StatTile, Stepper, Timeline, ViewSwitcher,
} from "@cc/ui/blocks";

const STAGES = [
  { id: "draft", title: "Draft", tone: "gray" },
  { id: "pending", title: "Pending approval", tone: "amber" },
  { id: "approved", title: "Approved", tone: "blue" },
  { id: "ordered", title: "Ordered", tone: "violet" },
  { id: "received", title: "Received", tone: "green" },
];

interface Request {
  id: number;
  title: string;
  vendor: string;
  amount: number;
  stage: string;
  requester: string;
  due: string;
  chips: (string | { label: string; variant?: "destructive" | "warning" | "success" })[];
}

const SEED: Request[] = [
  { id: 101, title: "Hydraulic press spares", vendor: "Kirloskar Pneumatic", amount: 482000, stage: "pending", requester: "Asha Rao", due: "2026-12-12", chips: [{ label: "Urgent", variant: "destructive" }, "Plant 2"] },
  { id: 102, title: "Cutting inserts, 200 pcs", vendor: "Sandvik India", amount: 126500, stage: "approved", requester: "Ravi Nair", due: "2026-12-15", chips: ["Tooling"] },
  { id: 103, title: "Forklift battery pack", vendor: "Exide Industries", amount: 1260000, stage: "pending", requester: "Priya Menon", due: "2026-12-18", chips: [{ label: "Over budget", variant: "warning" }, "Stores"] },
  { id: 104, title: "Safety gloves, 500 pairs", vendor: "Karam Safety", amount: 84000, stage: "ordered", requester: "Chen Wei", due: "2026-12-09", chips: ["PPE"] },
  { id: 105, title: "Gate valves DN80", vendor: "L&T Valves", amount: 318000, stage: "draft", requester: "Asha Rao", due: "2026-12-22", chips: ["Plant 1"] },
  { id: 106, title: "Coolant, 20 drums", vendor: "Castrol India", amount: 214000, stage: "received", requester: "Ravi Nair", due: "2026-12-03", chips: [{ label: "Delivered", variant: "success" }] },
  { id: 107, title: "Laser printer toner", vendor: "HP India", amount: 38500, stage: "received", requester: "Priya Menon", due: "2026-12-02", chips: ["Office"] },
  { id: 108, title: "Bearing set, SKF 6205", vendor: "SKF India", amount: 96000, stage: "ordered", requester: "Chen Wei", due: "2026-12-20", chips: ["Spares"] },
  { id: 109, title: "Welding wire, 40 spools", vendor: "Ador Welding", amount: 152000, stage: "approved", requester: "Asha Rao", due: "2026-12-26", chips: ["Plant 2"] },
];

const SPEND = [
  { month: "Jul", spend: 1850000, budget: 2400000 },
  { month: "Aug", spend: 2320000, budget: 2400000 },
  { month: "Sep", spend: 1980000, budget: 2400000 },
  { month: "Oct", spend: 2870000, budget: 2800000 },
  { month: "Nov", spend: 3410000, budget: 3000000 },
  { month: "Dec", spend: 1760000, budget: 3000000 },
];

const BY_VENDOR = [
  { name: "Exide Industries", value: 1260000 },
  { name: "Kirloskar Pneumatic", value: 482000 },
  { name: "L&T Valves", value: 318000 },
  { name: "Castrol India", value: 214000 },
  { name: "Others", value: 596000 },
];

const rupees = (n: number): string => (n >= 100000 ? `${(n / 100000).toFixed(n % 100000 === 0 ? 0 : 2)} L` : n.toLocaleString("en-IN"));

function stageOf(id: string) {
  return STAGES.find((s) => s.id === id) ?? STAGES[0];
}

export default function PurchaseRequests() {
  const [rows, setRows] = useState<Request[]>(SEED);
  const [view, setView] = useState("table");
  const [q, setQ] = useState("");
  const [only, setOnly] = useState<string[]>([]);
  const [sort, setSort] = useState("due");
  const [openId, setOpenId] = useState<number | null>(null);
  const [vendorEdit, setVendorEdit] = useState<Record<number, string>>({});
  const open = rows.find((r) => r.id === openId) ?? null;

  const move = (id: string | number, to: string, index: number) =>
    setRows((all) => {
      const item = all.find((r) => r.id === id);
      if (!item) return all;
      const rest = all.filter((r) => r.id !== id);
      const inCol = rest.filter((r) => r.stage === to);
      const before = inCol[index];
      const at = before ? rest.indexOf(before) : inCol.length ? rest.indexOf(inCol[inCol.length - 1]) + 1 : rest.length;
      return [...rest.slice(0, at), { ...item, stage: to }, ...rest.slice(at)];
    });

  const shown = useMemo(() => {
    const text = q.trim().toLowerCase();
    const list = rows.filter((r) => (!text || `${r.title} ${r.vendor} ${r.requester}`.toLowerCase().includes(text)) && only.every((f) => (f === "mine" ? r.requester === "Asha Rao" : f === "urgent" ? r.chips.some((c) => typeof c !== "string" && c.label === "Urgent") : true)));
    return [...list].sort((a, b) => (sort === "amount" ? b.amount - a.amount : a.due.localeCompare(b.due)));
  }, [rows, q, only, sort]);


  const pageOf = (active: string) =>
        active === "pipeline" ? (
          <div className="flex flex-col gap-4">
            <PageHeader title="Where requests stand" description="Drag a request to the next stage, or lift it with Space." />
            <KanbanBoard
              columns={STAGES}
              items={rows.map((r) => ({ ...r, assignee: r.requester, chips: [rupees(r.amount), ...r.chips] }))}
              columnOf={(r) => r.stage}
              onMove={move}
              onItemClick={(r) => setOpenId(r.id)}
            />
          </div>
        ) : active === "requests" ? (
          <div className="flex flex-col gap-4">
            <PageHeader title="All requests" description={`${shown.length} of ${rows.length} requests`} />
            <ViewSwitcher value={view} onValueChange={setView} actions={<Button size="sm" icon="Plus">New</Button>} />
            <FilterBar
              search={q}
              onSearchChange={setQ}
              searchPlaceholder="Search requests"
              filters={[{ id: "mine", label: "Mine", active: only.includes("mine") }, { id: "urgent", label: "Urgent", active: only.includes("urgent") }]}
              onFilterToggle={(id) => setOnly((o) => (o.includes(id) ? o.filter((x) => x !== id) : [...o, id]))}
              sort={{ options: [{ id: "due", label: "Due date" }, { id: "amount", label: "Amount" }], value: sort, onChange: setSort }}
            />
            {view === "board" ? (
              <KanbanBoard columns={STAGES} items={shown.map((r) => ({ ...r, assignee: r.requester, chips: [rupees(r.amount), ...r.chips] }))} columnOf={(r) => r.stage} onMove={move} onItemClick={(r) => setOpenId(r.id)} />
            ) : view === "calendar" ? (
              <CalendarMonth today="2026-12-07" events={shown.map((r) => ({ id: r.id, title: r.title, start: r.due, tone: stageOf(r.stage).tone }))} onEventClick={(e) => setOpenId(Number(e.id))} />
            ) : (
              <DataTable
                filterable={false}
                pageSize={8}
                onRowClick={(row) => setOpenId(Number(row.id))}
                columns={[
                  { key: "title", header: "Request" },
                  { key: "vendor", header: "Vendor" },
                  { key: "stage", header: "Stage", cell: ({ value }) => <span className="text-xs">{stageOf(String(value)).title}</span> },
                  { key: "requester", header: "Requester" },
                  { key: "due", header: "Due" },
                  { key: "amount", header: "Amount", align: "right", cell: ({ value }) => rupees(Number(value)) },
                ]}
                data={shown as unknown as Record<string, unknown>[]}
              />
            )}
          </div>
        ) : (
          <div className="flex flex-col gap-4">
            <PageHeader title="Spend at a glance" description="Spend, stages and the deliveries of December." />
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              <StatTile label="Open requests" value={rows.filter((r) => r.stage !== "received").length} delta="+2" deltaLabel="this week" icon="Inbox" />
              <StatTile label="Awaiting approval" value={rows.filter((r) => r.stage === "pending").length} icon="Clock" />
              <StatTile label="Spend this month" value="17.6 L" delta="-48%" deltaLabel="vs November" icon="Wallet" good={false} />
              <StatTile label="Delivered on time" value="92%" delta="+4%" deltaLabel="vs October" icon="CircleCheck" />
            </div>
            <div className="grid gap-4 lg:grid-cols-2">
              <BarChartCard title="Spend against budget" description="By month, in rupees" xKey="month" data={SPEND} series={[{ key: "spend", label: "Spend" }, { key: "budget", label: "Budget" }]} />
              <DonutChartCard title="Spend by vendor" description="Open requests" data={BY_VENDOR} totalLabel="Open spend" />
            </div>
            <div className="grid items-start gap-4 lg:grid-cols-2">
              <AreaChartCard title="Requests raised" description="By month" xKey="month" data={SPEND.map((s, i) => ({ month: s.month, requests: [14, 19, 16, 24, 28, 11][i] }))} />
              <CalendarMonth today="2026-12-07" defaultMonth={{ year: 2026, month: 11 }} events={rows.map((r) => ({ id: r.id, title: r.title, start: r.due, tone: stageOf(r.stage).tone }))} onEventClick={(e) => setOpenId(Number(e.id))} />
            </div>
          </div>
        );

  const panel = open ? (
        <RecordPanel
          open
          onOpenChange={(o) => !o && setOpenId(null)}
          title={open.title}
          subtitle={`PR-${open.id}`}
          status={{ label: stageOf(open.stage).title, tone: stageOf(open.stage).tone }}
          fields={[
            { label: "Vendor", value: vendorEdit[open.id] ?? open.vendor, edit: <Input value={vendorEdit[open.id] ?? open.vendor} onChange={(e) => setVendorEdit({ ...vendorEdit, [open.id]: e.target.value })} aria-label="Vendor" /> },
            { label: "Amount", value: rupees(open.amount) },
            { label: "Requester", value: open.requester },
            { label: "Needed by", value: open.due },
          ]}
          activity={
            <Timeline
              items={[
                { id: 1, icon: "Check", tone: "green", who: open.requester, what: "raised the request", when: "3 days ago" },
                { id: 2, icon: "Clock", tone: "amber", who: "Finance", what: "asked for a second quote", when: "2 days ago", detail: "Add the quote of one more vendor before approval." },
                { id: 3, icon: "Circle", who: "Asha Rao", what: "attached the quote", when: "Yesterday" },
              ]}
            />
          }
          footer={
            <>
              <Button variant="ghost" onClick={() => setOpenId(null)}>Close</Button>
              <Button variant="destructive">Reject</Button>
              <Button onClick={() => move(open.id, "approved", 0)}>Approve</Button>
            </>
          }
        >
          <div className="mt-4">
            <Stepper steps={[{ id: "draft", label: "Draft" }, { id: "pending", label: "Review" }, { id: "approved", label: "Approved" }]} current={open.stage === "draft" ? "draft" : open.stage === "pending" ? "pending" : "approved"} />
          </div>
        </RecordPanel>
      ) : null;

  return (
    <AppShell
      title="Purchase requests"
      nav={[
        { id: "pipeline", label: "Pipeline", icon: "Columns3", meta: String(rows.length) },
        { id: "requests", label: "Requests", icon: "Table2" },
        { id: "overview", label: "Overview", icon: "LayoutDashboard" },
      ]}
      actions={<Button size="sm" icon="Plus">New request</Button>}
    >
      {(active: string) => (
        <>
          {pageOf(active)}
          {panel}
        </>
      )}
    </AppShell>
  );
}
