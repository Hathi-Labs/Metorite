import { useCallback, useEffect, useMemo, useState } from "react";
import { format, isThisWeek, parseISO } from "date-fns";

import {
  Badge, Button, CalendarMonth, Card, CardContent, CardHeader, CardTitle, DataTable, Dialog, DialogContent, DialogFooter,
  DialogHeader, DialogTitle, EmptyState, Input, Label, PageHeader, Select, SelectContent, SelectItem, SelectTrigger,
  SelectValue, StatTile, Textarea, ViewSwitcher, useToast,
} from "@cc/ui/blocks";
import type { StudioDataDoor } from "@cc/ui/blocks";

import { STATUSES, statusOf } from "./status";

/** One field visit: the fields of data/visit.json, with the record id. */
interface Visit {
  id: string;
  customer?: string;
  engineer?: string;
  when?: string;
  status?: string;
  notes?: string;
}

const day = (when?: string) => (when ? format(parseISO(when), "d MMM yyyy, HH:mm") : "Not planned");
// A datetime field takes a date and time with seconds and an offset, so a write sends toISOString(). The input
// shows the local time of the stored value, without seconds.
const toInput = (when?: string) => (when ? format(parseISO(when), "yyyy-MM-dd'T'HH:mm") : "");
const EMPTY = { customer: "", when: "", status: "planned", notes: "" };

export default function Screen({ door }: { door: StudioDataDoor }) {
  const toast = useToast();
  const [rows, setRows] = useState<Visit[]>([]);
  const [loading, setLoading] = useState(true);
  const [view, setView] = useState("table");
  const [editing, setEditing] = useState<Visit | null>(null);
  const [form, setForm] = useState(EMPTY);
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setRows((await door.read({ action: "object:visit.list" })) as unknown as Visit[]);
    setLoading(false);
  }, [door]);
  useEffect(() => {
    void load();
  }, [load]);

  const edit = (visit: Visit | null) => {
    setEditing(visit ?? { id: "" });
    setForm(visit ? { customer: visit.customer ?? "", when: toInput(visit.when), status: visit.status ?? "planned", notes: visit.notes ?? "" } : EMPTY);
  };

  // A write waits for the viewer to approve it, so Save stays off until the door answers. Read the rows again after it.
  const save = async () => {
    if (saving) return;
    setSaving(true);
    try {
      const data = { ...form, customer: form.customer.trim(), when: form.when ? new Date(form.when).toISOString() : null };
      const res = editing?.id
        ? await door.run("object:visit.update", { id: editing.id, data })
        : await door.run("object:visit.create", { data });
      toast.show({ variant: res.ok ? "success" : "error", title: res.ok ? "Visit saved." : res.message ?? "Not saved." });
      setEditing(null);
      if (res.ok) await load();
    } finally {
      setSaving(false);
    }
  };

  const thisWeek = useMemo(() => rows.filter((r) => r.when && isThisWeek(parseISO(r.when), { weekStartsOn: 1 })), [rows]);

  return (
    <div className="flex flex-col gap-4 p-4">
      <PageHeader
        title="Field visits"
        description="Plan, run and close the visits to customer sites."
        actions={<Button variant="primary" icon="Plus" onClick={() => edit(null)}>Plan a visit</Button>}
      />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <StatTile label="This week" value={thisWeek.length} icon="CalendarDays" />
        {STATUSES.map((s) => (
          <StatTile key={s.id} label={s.title} value={rows.filter((r) => (r.status ?? "planned") === s.id).length} icon={s.icon} />
        ))}
      </div>
      <ViewSwitcher views={[{ id: "table", label: "Table", icon: "Table2" }, { id: "calendar", label: "Calendar", icon: "CalendarDays" }]} value={view} onValueChange={setView} />
      {!loading && !rows.length ? (
        <EmptyState icon="MapPin" title="No visits yet" description="Plan the first visit to a customer site." />
      ) : view === "calendar" ? (
        <CalendarMonth
          weekStartsOn={1}
          events={rows.filter((r) => r.when).map((r) => ({ id: r.id, title: r.customer ?? "Visit", start: String(r.when), tone: statusOf(r.status).tone }))}
          onEventClick={(e) => edit(rows.find((r) => r.id === String(e.id)) ?? null)}
        />
      ) : (
        <Card>
          <CardHeader>
            <CardTitle>All visits</CardTitle>
          </CardHeader>
          <CardContent>
            <DataTable
              pageSize={10}
              filterable
              searchPlaceholder="Search visits"
              onRowClick={(row) => edit(row as unknown as Visit)}
              columns={[
                { key: "customer", header: "Customer" },
                { key: "engineer", header: "Engineer" },
                { key: "when", header: "When", cell: ({ value }) => day(value ? String(value) : undefined) },
                { key: "status", header: "Status", cell: ({ value }) => <Badge variant={statusOf(String(value)).badge}>{statusOf(String(value)).title}</Badge> },
              ]}
              data={rows as unknown as Record<string, unknown>[]}
            />
          </CardContent>
        </Card>
      )}

      <Dialog open={editing !== null} onOpenChange={(o) => !o && setEditing(null)}>
        <DialogContent size="md">
          <DialogHeader>
            <DialogTitle>{editing?.id ? "Change the visit" : "Plan a visit"}</DialogTitle>
          </DialogHeader>
          <div className="flex flex-col gap-3">
            <Label htmlFor="fv-customer">Customer</Label>
            <Input id="fv-customer" value={form.customer} onChange={(e) => setForm({ ...form, customer: e.target.value })} />
            <Label htmlFor="fv-when">When</Label>
            <Input id="fv-when" type="datetime-local" value={form.when} onChange={(e) => setForm({ ...form, when: e.target.value })} />
            <Label>Status</Label>
            <Select value={form.status} onValueChange={(status) => setForm({ ...form, status })}>
              <SelectTrigger aria-label="Status">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {STATUSES.map((s) => (
                  <SelectItem key={s.id} value={s.id}>{s.title}</SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Label htmlFor="fv-notes">Notes</Label>
            <Textarea id="fv-notes" rows={3} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} />
          </div>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setEditing(null)}>Cancel</Button>
            <Button variant="primary" disabled={saving || !form.customer.trim()} onClick={() => void save()}>
              {saving ? "Saving" : "Save visit"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
