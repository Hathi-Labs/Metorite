import { useCallback, useEffect, useMemo, useState } from "react";

import {
  AppShell, BarChartCard, Button, CalendarMonth, DataTable, Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle,
  DonutChartCard, EmptyState, FilterBar, Input, KanbanBoard, Label, PageHeader, RecordPanel, StatTile, Stepper,
  ViewSwitcher, formatMoney, moneyMinor, moneyValue, sumMoney, useToast,
} from "@cc/ui/blocks";
import type { MoneyValue, StudioDataDoor } from "@cc/ui/blocks";

/** One purchase request: the fields of data/request.json, with the record id. */
interface Request {
  id: string;
  item?: string;
  requester?: string;
  vendor?: string;
  quantity?: number;
  /** A money field: `{minor, currency}`, with `minor` in paise for INR. */
  amount?: MoneyValue;
  needed_by?: string;
  status?: string;
  reason?: string;
}

const STAGES = [
  { id: "draft", title: "Draft", tone: "gray" },
  { id: "submitted", title: "Submitted", tone: "amber" },
  { id: "approved", title: "Approved", tone: "blue" },
  { id: "ordered", title: "Ordered", tone: "violet" },
  { id: "rejected", title: "Rejected", tone: "red" },
];

const stageOf = (id?: string) => STAGES.find((s) => s.id === id) ?? STAGES[0];
// Money shows with formatMoney, and a total adds in paise with sumMoney. Never add moneyValue, which gives rupees.
const money = (value: unknown) => formatMoney(value) || "-";

export default function Screen({ door }: { door: StudioDataDoor }) {
  const toast = useToast();
  const [rows, setRows] = useState<Request[]>([]);
  const [loading, setLoading] = useState(true);
  const [view, setView] = useState("table");
  const [q, setQ] = useState("");
  const [sort, setSort] = useState("needed_by");
  const [openId, setOpenId] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [draft, setDraft] = useState({ item: "", vendor: "", amount: "" });

  const load = useCallback(async () => {
    setLoading(true);
    setRows((await door.read({ action: "object:request.list" })) as unknown as Request[]);
    setLoading(false);
  }, [door]);
  useEffect(() => {
    void load();
  }, [load]);

  // A write waits for the viewer to approve it. Read the rows again after it.
  const write = async (action: string, args: Record<string, unknown>, done: string) => {
    const res = await door.run(action, args);
    toast.show({ variant: res.ok ? "success" : "error", title: res.ok ? done : res.message ?? "Not saved." });
    if (res.ok) await load();
  };
  const move = (id: string | number, to: string) => write("object:request.update", { id, data: { status: to } }, "Request moved.");

  const shown = useMemo(() => {
    const text = q.trim().toLowerCase();
    const list = rows.filter((r) => !text || `${r.item} ${r.vendor} ${r.requester}`.toLowerCase().includes(text));
    return [...list].sort((a, b) => (sort === "amount" ? moneyMinor(b.amount) - moneyMinor(a.amount) : String(a.needed_by).localeCompare(String(b.needed_by))));
  }, [rows, q, sort]);
  const open = rows.find((r) => r.id === openId) ?? null;
  const openSpend = sumMoney(rows.filter((r) => r.status !== "ordered" && r.status !== "rejected").map((r) => r.amount));
  // The chart reads numbers: the total of each vendor, in rupees.
  const byVendor = Object.entries(
    rows.reduce<Record<string, unknown[]>>((acc, r) => ({ ...acc, [r.vendor ?? "-"]: [...(acc[r.vendor ?? "-"] ?? []), r.amount] }), {}),
  ).map(([vendor, amounts]) => ({ vendor, amount: moneyValue(sumMoney(amounts)) }));

  const board = (items: Request[]) => (
    <KanbanBoard
      columns={STAGES}
      items={items.map((r) => ({ ...r, title: r.item ?? "", assignee: r.requester, chips: [money(r.amount)] }))}
      columnOf={(r) => r.status ?? "draft"}
      onMove={(id, to) => void move(id, to)}
      onItemClick={(r) => setOpenId(r.id)}
    />
  );

  const requests = (
    <div className="flex flex-col gap-4">
      <PageHeader title="All requests" description={`${shown.length} of ${rows.length} requests`} />
      <ViewSwitcher value={view} onValueChange={setView} />
      <FilterBar
        search={q}
        onSearchChange={setQ}
        searchPlaceholder="Search requests"
        sort={{ options: [{ id: "needed_by", label: "Needed by" }, { id: "amount", label: "Amount" }], value: sort, onChange: setSort }}
      />
      {!loading && !rows.length ? (
        <EmptyState icon="ShoppingCart" title="No requests yet" description="Raise the first request." action={<Button variant="primary" icon="Plus" onClick={() => setAdding(true)}>New request</Button>} />
      ) : view === "board" ? (
        board(shown)
      ) : view === "calendar" ? (
        <CalendarMonth events={shown.filter((r) => r.needed_by).map((r) => ({ id: r.id, title: r.item ?? "", start: String(r.needed_by), tone: stageOf(r.status).tone }))} onEventClick={(e) => setOpenId(String(e.id))} />
      ) : (
        <DataTable
          pageSize={10}
          filterable={false}
          onRowClick={(row) => setOpenId(String(row.id))}
          columns={[
            { key: "item", header: "Item" },
            { key: "vendor", header: "Vendor" },
            { key: "status", header: "Status", cell: ({ value }) => stageOf(String(value)).title },
            { key: "needed_by", header: "Needed by" },
            { key: "amount", header: "Amount", align: "right", cell: ({ value }) => money(value) },
          ]}
          data={shown as unknown as Record<string, unknown>[]}
        />
      )}
    </div>
  );

  const overview = (
    <div className="flex flex-col gap-4">
      <PageHeader title="Spend at a glance" description="Open spend and the requests by stage." />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3">
        <StatTile label="Open requests" value={rows.filter((r) => r.status === "submitted").length} icon="Inbox" />
        <StatTile label="Approved" value={rows.filter((r) => r.status === "approved").length} icon="CircleCheck" />
        <StatTile label="Open spend" value={money(openSpend)} icon="Wallet" />
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <DonutChartCard title="By stage" data={STAGES.map((s) => ({ name: s.title, value: rows.filter((r) => (r.status ?? "draft") === s.id).length }))} totalLabel="Requests" />
        <BarChartCard title="Amount by vendor" xKey="vendor" data={byVendor} series={[{ key: "amount", label: "Amount" }]} />
      </div>
    </div>
  );

  return (
    <>
      <AppShell
        title="Purchase requests"
        nav={[
          { id: "pipeline", label: "Pipeline", icon: "Columns3", meta: String(rows.length) },
          { id: "requests", label: "Requests", icon: "Table2" },
          { id: "overview", label: "Overview", icon: "LayoutDashboard" },
        ]}
        actions={<Button variant="primary" size="sm" icon="Plus" onClick={() => setAdding(true)}>New request</Button>}
      >
        {(active: string) =>
          active === "pipeline" ? (
            <div className="flex flex-col gap-4">
              <PageHeader title="Where requests stand" description="Drag a request to its next stage." />
              {board(rows)}
            </div>
          ) : active === "overview" ? overview : requests
        }
      </AppShell>

      {open ? (
        <RecordPanel
          open
          onOpenChange={(o) => !o && setOpenId(null)}
          title={open.item ?? "Request"}
          status={{ label: stageOf(open.status).title, tone: stageOf(open.status).tone }}
          fields={[
            { label: "Vendor", value: open.vendor ?? "-" },
            { label: "Amount", value: money(open.amount) },
            { label: "Requester", value: open.requester ?? "-" },
            { label: "Needed by", value: open.needed_by ?? "-" },
            { label: "Reason", value: open.reason ?? "-" },
          ]}
          footer={
            <>
              <Button variant="ghost" onClick={() => setOpenId(null)}>Close</Button>
              <Button variant="destructive" onClick={() => void move(open.id, "rejected")}>Reject</Button>
              <Button variant="primary" onClick={() => void move(open.id, "approved")}>Approve</Button>
            </>
          }
        >
          <div className="mt-4">
            <Stepper steps={[{ id: "draft", label: "Draft" }, { id: "submitted", label: "Review" }, { id: "approved", label: "Approved" }, { id: "ordered", label: "Ordered" }]} current={open.status === "rejected" ? "submitted" : open.status ?? "draft"} />
          </div>
        </RecordPanel>
      ) : null}

      <Dialog open={adding} onOpenChange={setAdding}>
        <DialogContent size="sm">
          <DialogHeader>
            <DialogTitle>New request</DialogTitle>
          </DialogHeader>
          <div className="flex flex-col gap-3">
            <Label htmlFor="pr-item">Item</Label>
            <Input id="pr-item" value={draft.item} onChange={(e) => setDraft({ ...draft, item: e.target.value })} />
            <Label htmlFor="pr-vendor">Vendor</Label>
            <Input id="pr-vendor" value={draft.vendor} onChange={(e) => setDraft({ ...draft, vendor: e.target.value })} />
            <Label htmlFor="pr-amount">Amount</Label>
            <Input id="pr-amount" type="number" value={draft.amount} onChange={(e) => setDraft({ ...draft, amount: e.target.value })} />
          </div>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setAdding(false)}>Cancel</Button>
            <Button
              variant="primary"
              disabled={!draft.item.trim()}
              onClick={async () => {
                setAdding(false);
                const amount = { minor: moneyMinor(draft.amount), currency: "INR" };
                await write("object:request.create", { data: { item: draft.item.trim(), vendor: draft.vendor.trim(), amount, status: "submitted" } }, "Request sent.");
                setDraft({ item: "", vendor: "", amount: "" });
              }}
            >
              Send request
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
