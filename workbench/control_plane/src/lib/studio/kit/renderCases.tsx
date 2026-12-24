/**
 * One render case for EVERY export of `@cc/ui/blocks` (STU-CF-R1, task 5554).
 *
 * Two fences read this table. `renderEveryExport.test.tsx` draws each case to markup and compares
 * the names with `Object.keys(blocks)`, so a new export with no case fails. `e2e/studio-kit-every-export.spec.ts`
 * draws the same cases in the real locked frame (`renderEveryExportFixture.tsx`). A case gives
 * sensible props, so it is the guard against an export that crashes when it draws.
 *
 * A name that is a type is not an export at run time, so it needs no case. A part that must sit inside
 * another (a `CardTitle` in a `Card`) has its case inside its parent.
 */
import type { ReactElement, ReactNode } from "react";

import * as blocks from "@cc/ui/blocks";
import { SAMPLE_FIELDS, SAMPLE_ROWS, makeSampleDoor } from "@/lib/studio/sampleDoor";

const b = blocks as unknown as Record<string, any>;
const noop = () => undefined;

/** A component that calls a function of the kit while it draws, and prints the result. */
function Probe({ run }: { run: () => unknown }): ReactElement {
  const out = run();
  return <span data-probe="">{typeof out === "string" ? out : JSON.stringify(out ?? null)}</span>;
}

const ROWS = [
  { id: "a", name: "Asha", email: "asha.krishnamurthy@examplecorp.com", total: { minor: 125000, currency: "INR" }, qty: 12, due: "2026-11-04" },
  { id: "b", name: "Ravi", email: "ravi@example.com", total: { minor: 98000000, currency: "INR" }, qty: 3, due: "2026-11-06" },
];
const COLUMNS = [
  { key: "name", header: "Name", minWidth: 120 },
  { key: "email", header: "Email", truncate: true, width: 180 },
  { key: "total", header: "Total" },
  { key: "qty", header: "Qty" },
  { key: "due", header: "Due" },
];
const LANES = [
  { id: "todo", title: "To do", tone: "gray" },
  { id: "doing", title: "Doing", tone: "blue" },
  { id: "done", title: "Done", tone: "green" },
];
const CARDS = [
  { id: 1, title: "Gate valves", column: "todo", chips: ["Urgent"], assignee: "Asha Rao" },
  { id: 2, title: "Press spares", column: "doing" },
];
const EVENTS = [{ id: "e1", title: "Site visit", date: "2026-12-08" }];
const SERIES = [
  { month: "Jan", spend: 120000, budget: 150000 },
  { month: "Feb", spend: 240000, budget: 150000 },
];

function inCard(node: ReactNode): ReactElement {
  return <b.Card>{node}</b.Card>;
}

export const KIT_RENDER_CASES: Record<string, () => ReactElement> = {
  // The blocks of the app.
  StudioStat: () => <b.StudioStat data={{ label: "Visits", measure: 0 }} rows={[{ count: 3 }]} />,
  StudioBlockState: () => (
    <b.StudioBlockState shape="tile" noun="visits" loading={false} error="It broke" forbidden={false} rows={0} filtersActive={false} onRetry={noop} />
  ),
  StudioDetail: () => <b.StudioDetail fields={SAMPLE_FIELDS} record={SAMPLE_ROWS[0]} title="Visit" />,
  StudioForm: () => <b.StudioForm fields={SAMPLE_FIELDS.slice(0, 4)} door={makeSampleDoor()} action="object:visit.create" title="New visit" />,
  StudioTable: () => (
    <b.StudioTable data={{ fields: SAMPLE_FIELDS.slice(0, 4), title: "Visits" }} rows={SAMPLE_ROWS} door={makeSampleDoor()} source={{ action: "object:visit.list" }} />
  ),
  StudioBoard: () => (
    <b.StudioBoard
      data={{ fields: SAMPLE_FIELDS, groupBy: "status", titleField: "title", cardFields: ["owner"] }}
      rows={SAMPLE_ROWS}
      door={null}
    />
  ),
  // Cards and tables.
  Card: () => (
    <b.Card>
      <b.CardHeader>
        <b.CardTitle>Spend</b.CardTitle>
        <b.CardDescription>This month</b.CardDescription>
      </b.CardHeader>
      <b.CardContent>Body</b.CardContent>
      <b.CardFooter>Foot</b.CardFooter>
    </b.Card>
  ),
  CardHeader: () => inCard(<b.CardHeader>Head</b.CardHeader>),
  CardTitle: () => inCard(<b.CardTitle>Title</b.CardTitle>),
  CardDescription: () => inCard(<b.CardDescription>Words</b.CardDescription>),
  CardContent: () => inCard(<b.CardContent>Body</b.CardContent>),
  CardFooter: () => inCard(<b.CardFooter>Foot</b.CardFooter>),
  Table: () => (
    <b.Table>
      <b.TableCaption>Caption</b.TableCaption>
      <b.TableHeader>
        <b.TableRow>
          <b.TableHead>Ticket</b.TableHead>
        </b.TableRow>
      </b.TableHeader>
      <b.TableBody>
        <b.TableRow>
          <b.TableCell truncate>meera.krishnamurthy@examplecorp.com</b.TableCell>
        </b.TableRow>
      </b.TableBody>
    </b.Table>
  ),
  TableHeader: () => <table><b.TableHeader><tr><th>H</th></tr></b.TableHeader></table>,
  TableBody: () => <table><b.TableBody><tr><td>B</td></tr></b.TableBody></table>,
  TableRow: () => <table><tbody><b.TableRow><td>R</td></b.TableRow></tbody></table>,
  TableHead: () => <table><thead><tr><b.TableHead>H</b.TableHead></tr></thead></table>,
  TableCell: () => <table><tbody><tr><b.TableCell>SUP-0001</b.TableCell></tr></tbody></table>,
  TableCaption: () => <table><b.TableCaption>Caption</b.TableCaption></table>,
  DataTable: () => <b.DataTable columns={COLUMNS} data={ROWS} pageSize={5} />,
  OverflowTip: () => <div style={{ width: 80 }}><b.OverflowTip>A long line of text that does not fit</b.OverflowTip></div>,
  formatMoney: () => <Probe run={() => [b.formatMoney({ minor: 125000, currency: "INR" }), b.formatMoney(12500000)]} />,
  linkId: () => <Probe run={() => [b.linkId("p1"), b.linkId({ id: "p2" }), b.linkId([{ id: "p3" }]), b.linkId(null)]} />,
  linkIds: () => <Probe run={() => b.linkIds([{ id: "a" }, "b", null])} />,
  sameLink: () => <Probe run={() => [b.sameLink({ id: "a" }, "a"), b.sameLink(null, null)]} />,
  moneyValue: () => <Probe run={() => [b.moneyValue({ minor: 125000, currency: "INR" }), b.moneyValue("1,250.5"), b.moneyValue(7), b.moneyValue(undefined)]} />,
  moneyMinor: () => <Probe run={() => [b.moneyMinor({ minor: 125000, currency: "INR" }), b.moneyMinor(1250), b.moneyMinor(undefined)]} />,
  sumMoney: () => <Probe run={() => [b.sumMoney([{ minor: 100, currency: "INR" }, { minor: 50, currency: "INR" }]), b.sumMoney([])]} />,
  useMe: () => <Probe run={() => [b.useMe()]} />,
  useChangesLeft: () => <Probe run={() => [b.useChangesLeft({ scope: "t", read: async () => [], run: async () => ({ ok: true }) }, false)]} />,
  formatNumber: () => <Probe run={() => [b.formatNumber(1234567), b.formatNumber(42)]} />,
  // Dialog and Sheet.
  Dialog: () => (
    <b.Dialog open>
      <b.DialogTrigger>Open</b.DialogTrigger>
      <b.DialogContent>
        <b.DialogHeader>
          <b.DialogTitle>Title</b.DialogTitle>
          <b.DialogDescription>Words</b.DialogDescription>
        </b.DialogHeader>
        <b.DialogFooter>
          <b.DialogClose>Close</b.DialogClose>
        </b.DialogFooter>
      </b.DialogContent>
    </b.Dialog>
  ),
  DialogTrigger: () => <b.Dialog><b.DialogTrigger>Open</b.DialogTrigger></b.Dialog>,
  DialogClose: () => <b.Dialog open><b.DialogContent><b.DialogTitle>T</b.DialogTitle><b.DialogClose>Close</b.DialogClose></b.DialogContent></b.Dialog>,
  DialogContent: () => <b.Dialog open><b.DialogContent><b.DialogTitle>T</b.DialogTitle>Body</b.DialogContent></b.Dialog>,
  DialogHeader: () => <b.Dialog open><b.DialogContent><b.DialogHeader><b.DialogTitle>T</b.DialogTitle></b.DialogHeader></b.DialogContent></b.Dialog>,
  DialogTitle: () => <b.Dialog open><b.DialogContent><b.DialogTitle>Title</b.DialogTitle></b.DialogContent></b.Dialog>,
  DialogDescription: () => <b.Dialog open><b.DialogContent><b.DialogTitle>T</b.DialogTitle><b.DialogDescription>Words</b.DialogDescription></b.DialogContent></b.Dialog>,
  DialogFooter: () => <b.Dialog open><b.DialogContent><b.DialogTitle>T</b.DialogTitle><b.DialogFooter>Foot</b.DialogFooter></b.DialogContent></b.Dialog>,
  Sheet: () => (
    <b.Sheet open>
      <b.SheetTrigger>Open</b.SheetTrigger>
      <b.SheetContent>
        <b.SheetHeader>
          <b.SheetTitle>Title</b.SheetTitle>
          <b.SheetDescription>Words</b.SheetDescription>
        </b.SheetHeader>
        <b.SheetFooter>
          <b.SheetClose>Close</b.SheetClose>
        </b.SheetFooter>
      </b.SheetContent>
    </b.Sheet>
  ),
  SheetTrigger: () => <b.Sheet><b.SheetTrigger>Open</b.SheetTrigger></b.Sheet>,
  SheetClose: () => <b.Sheet open><b.SheetContent><b.SheetTitle>T</b.SheetTitle><b.SheetClose>Close</b.SheetClose></b.SheetContent></b.Sheet>,
  SheetContent: () => <b.Sheet open><b.SheetContent><b.SheetTitle>T</b.SheetTitle>Body</b.SheetContent></b.Sheet>,
  SheetHeader: () => <b.Sheet open><b.SheetContent><b.SheetHeader><b.SheetTitle>T</b.SheetTitle></b.SheetHeader></b.SheetContent></b.Sheet>,
  SheetTitle: () => <b.Sheet open><b.SheetContent><b.SheetTitle>Title</b.SheetTitle></b.SheetContent></b.Sheet>,
  SheetDescription: () => <b.Sheet open><b.SheetContent><b.SheetTitle>T</b.SheetTitle><b.SheetDescription>Words</b.SheetDescription></b.SheetContent></b.Sheet>,
  SheetFooter: () => <b.Sheet open><b.SheetContent><b.SheetTitle>T</b.SheetTitle><b.SheetFooter>Foot</b.SheetFooter></b.SheetContent></b.Sheet>,
  // Select, menus and tooltips.
  Select: () => (
    <b.Select defaultValue="open">
      <b.SelectTrigger>
        <b.SelectValue placeholder="Stage" />
      </b.SelectTrigger>
      <b.SelectContent>
        <b.SelectGroup>
          <b.SelectLabel>Stages</b.SelectLabel>
          <b.SelectItem value="open">Open</b.SelectItem>
          <b.SelectItem value="won">Won</b.SelectItem>
        </b.SelectGroup>
      </b.SelectContent>
    </b.Select>
  ),
  SelectContent: () => <b.Select><b.SelectTrigger><b.SelectValue placeholder="P" /></b.SelectTrigger><b.SelectContent><b.SelectItem value="a">A</b.SelectItem></b.SelectContent></b.Select>,
  SelectGroup: () => <b.Select><b.SelectTrigger><b.SelectValue placeholder="P" /></b.SelectTrigger><b.SelectContent><b.SelectGroup><b.SelectItem value="a">A</b.SelectItem></b.SelectGroup></b.SelectContent></b.Select>,
  SelectItem: () => <b.Select><b.SelectTrigger><b.SelectValue placeholder="P" /></b.SelectTrigger><b.SelectContent><b.SelectItem value="a">A</b.SelectItem></b.SelectContent></b.Select>,
  SelectLabel: () => <b.Select><b.SelectTrigger><b.SelectValue placeholder="P" /></b.SelectTrigger><b.SelectContent><b.SelectLabel>L</b.SelectLabel><b.SelectItem value="a">A</b.SelectItem></b.SelectContent></b.Select>,
  SelectTrigger: () => <b.Select><b.SelectTrigger><b.SelectValue placeholder="Pick" /></b.SelectTrigger><b.SelectContent><b.SelectItem value="a">A</b.SelectItem></b.SelectContent></b.Select>,
  SelectValue: () => <b.Select defaultValue="a"><b.SelectTrigger><b.SelectValue placeholder="Pick" /></b.SelectTrigger><b.SelectContent><b.SelectItem value="a">Alpha</b.SelectItem></b.SelectContent></b.Select>,
  DropdownMenu: () => (
    <b.DropdownMenu>
      <b.DropdownMenuTrigger>Menu</b.DropdownMenuTrigger>
      <b.DropdownMenuContent>
        <b.DropdownMenuLabel>Actions</b.DropdownMenuLabel>
        <b.DropdownMenuSeparator />
        <b.DropdownMenuItem>Edit</b.DropdownMenuItem>
      </b.DropdownMenuContent>
    </b.DropdownMenu>
  ),
  DropdownMenuTrigger: () => <b.DropdownMenu><b.DropdownMenuTrigger>Menu</b.DropdownMenuTrigger></b.DropdownMenu>,
  DropdownMenuContent: () => <b.DropdownMenu><b.DropdownMenuTrigger>M</b.DropdownMenuTrigger><b.DropdownMenuContent><b.DropdownMenuItem>E</b.DropdownMenuItem></b.DropdownMenuContent></b.DropdownMenu>,
  DropdownMenuItem: () => <b.DropdownMenu><b.DropdownMenuTrigger>M</b.DropdownMenuTrigger><b.DropdownMenuContent><b.DropdownMenuItem>Edit</b.DropdownMenuItem></b.DropdownMenuContent></b.DropdownMenu>,
  DropdownMenuLabel: () => <b.DropdownMenu><b.DropdownMenuTrigger>M</b.DropdownMenuTrigger><b.DropdownMenuContent><b.DropdownMenuLabel>L</b.DropdownMenuLabel></b.DropdownMenuContent></b.DropdownMenu>,
  DropdownMenuSeparator: () => <b.DropdownMenu><b.DropdownMenuTrigger>M</b.DropdownMenuTrigger><b.DropdownMenuContent><b.DropdownMenuSeparator /></b.DropdownMenuContent></b.DropdownMenu>,
  Tooltip: () => (
    <b.TooltipProvider>
      <b.Tooltip>
        <b.TooltipTrigger>Hover</b.TooltipTrigger>
        <b.TooltipContent>Words</b.TooltipContent>
      </b.Tooltip>
    </b.TooltipProvider>
  ),
  TooltipProvider: () => <b.TooltipProvider>Inside</b.TooltipProvider>,
  TooltipTrigger: () => <b.Tooltip><b.TooltipTrigger>Hover</b.TooltipTrigger></b.Tooltip>,
  TooltipContent: () => <b.Tooltip><b.TooltipTrigger>Hover</b.TooltipTrigger><b.TooltipContent>Words</b.TooltipContent></b.Tooltip>,
  // Small parts.
  Alert: () => (
    <b.Alert>
      <b.AlertTitle>Heads up</b.AlertTitle>
      <b.AlertDescription>Words</b.AlertDescription>
    </b.Alert>
  ),
  AlertTitle: () => <b.Alert><b.AlertTitle>Title</b.AlertTitle></b.Alert>,
  AlertDescription: () => <b.Alert><b.AlertDescription>Words</b.AlertDescription></b.Alert>,
  Avatar: () => <b.Avatar><b.AvatarImage src="" alt="A" /><b.AvatarFallback>AR</b.AvatarFallback></b.Avatar>,
  AvatarImage: () => <b.Avatar><b.AvatarImage src="" alt="A" /><b.AvatarFallback>AR</b.AvatarFallback></b.Avatar>,
  AvatarFallback: () => <b.Avatar><b.AvatarFallback>AR</b.AvatarFallback></b.Avatar>,
  Badge: () => <b.Badge variant="secondary">Open</b.Badge>,
  Label: () => <b.Label htmlFor="x">Name</b.Label>,
  Progress: () => <b.Progress value={40} />,
  Separator: () => <b.Separator />,
  Skeleton: () => <b.Skeleton className="h-4 w-24" />,
  Switch: () => <b.Switch checked onCheckedChange={noop} aria-label="On" />,
  // Tabs.
  Tabs: () => (
    <b.Tabs defaultValue="a">
      <b.TabsList>
        <b.TabsTrigger value="a">A</b.TabsTrigger>
        <b.TabsTrigger value="b">B</b.TabsTrigger>
      </b.TabsList>
      <b.TabsContent value="a">Panel A</b.TabsContent>
    </b.Tabs>
  ),
  TabsList: () => <b.Tabs defaultValue="a"><b.TabsList><b.TabsTrigger value="a">A</b.TabsTrigger></b.TabsList></b.Tabs>,
  TabsTrigger: () => <b.Tabs defaultValue="a"><b.TabsList><b.TabsTrigger value="a">A</b.TabsTrigger></b.TabsList></b.Tabs>,
  TabsContent: () => <b.Tabs defaultValue="a"><b.TabsContent value="a">Panel</b.TabsContent></b.Tabs>,
  // The frame of an app.
  AppShell: () => (
    <b.AppShell title="Expenses" nav={[{ id: "mine", label: "My claims", icon: "Wallet", meta: 3 }, { id: "all", label: "All" }]}>
      {(active: string) => <b.PageHeader title={active} />}
    </b.AppShell>
  ),
  PageHeader: () => <b.PageHeader title="Claims" description="Five open" actions={<b.Button>New</b.Button>} />,
  StatTile: () => (
    <div className="grid grid-cols-2 gap-2">
      <b.StatTile label="Claimed" value={{ minor: 125000, currency: "INR" }} delta="+12%" deltaLabel="vs last month" icon="Wallet" />
      <b.StatTile label="Open" value={4} />
    </div>
  ),
  EmptyState: () => <b.EmptyState title="Nothing yet" description="Add one" action={<b.Button>Add</b.Button>} />,
  FileDrop: () => <b.FileDrop onFiles={noop} accept=".csv" />,
  FileField: () => <b.FileField door={makeSampleDoor()} object="visit" field="photo" label="Photo" value={null} onChange={noop} />,
  FileView: () => <b.FileView door={makeSampleDoor()} object="visit" record="v1" field="photo" value={{ id: "123e4567-e89b-12d3-a456-426614174000" }} />,
  AppImage: () => <b.AppImage door={makeSampleDoor()} name="hero" fallback="No picture." />,
  // The patterns of Metorite.
  KanbanBoard: () => <b.KanbanBoard columns={LANES} items={CARDS} columnOf={(c: { column: string }) => c.column} onMove={noop} />,
  FilterBar: () => (
    <b.FilterBar
      search=""
      onSearchChange={noop}
      filters={[{ id: "mine", label: "Mine", active: true }]}
      onFilterToggle={noop}
      sort={{ options: [{ id: "due", label: "Due" }], value: "due", onChange: noop }}
    />
  ),
  RecordPanel: () => (
    <b.RecordPanel open onOpenChange={noop} title="Gate valves" subtitle="PR-0001" status={{ label: "Pending", tone: "amber" }} fields={[{ label: "Vendor", value: "Acme" }]} />
  ),
  ViewSwitcher: () => <b.ViewSwitcher defaultValue="board" actions={<b.Button size="sm">New</b.Button>} />,
  CalendarMonth: () => <b.CalendarMonth events={EVENTS} month={{ year: 2026, month: 11 }} today="2026-12-08" />,
  // Charts.
  AreaChartCard: () => <b.AreaChartCard title="Spend" data={SERIES} xKey="month" series={["spend"]} height={160} />,
  BarChartCard: () => <b.BarChartCard title="Spend" data={SERIES} xKey="month" series={["spend", "budget"]} height={160} />,
  LineChartCard: () => <b.LineChartCard title="Spend" data={SERIES} xKey="month" series={["spend"]} height={160} />,
  DonutChartCard: () => <b.DonutChartCard title="By vendor" data={[{ name: "Acme", value: 60 }, { name: "Zed", value: 40 }]} totalLabel="Total" />,
  chartTheme: () => <Probe run={() => b.chartTheme().format(1250000)} />,
  Stepper: () => <b.Stepper steps={[{ id: "a", label: "Draft" }, { id: "b", label: "Approved" }]} current="b" />,
  Timeline: () => <b.Timeline items={[{ id: 1, who: "Asha", what: "asked for a quote", when: "2 hours ago" }]} />,
  // Controls and helpers.
  Button: () => <b.Button variant="secondary" icon="Plus">New</b.Button>,
  Input: () => <b.Input aria-label="Name" placeholder="Name" icon="Search" />,
  Textarea: () => <b.Textarea aria-label="Notes" defaultValue="Words" />,
  Checkbox: () => <b.Checkbox aria-label="Done" checked onChange={noop} />,
  Icon: () => <b.Icon name="Wallet" size={16} />,
  useToast: () => {
    function Hook(): ReactElement {
      const t = b.useToast();
      // The shadcn form of Mira: `const { toast } = useToast()`. Both call forms must not throw.
      let called = "no";
      if (typeof t.toast === "function") {
        t.toast("Saved");
        t.toast({ title: "Could not save", description: "Try again", variant: "destructive" });
        called = "called";
      }
      return <span data-probe="">{typeof t === "object" && typeof t.show === "function" && typeof t.promise === "function" ? `toast ${typeof t.toast} ${called}` : "none"}</span>;
    }
    return <Hook />;
  },
};

/**
 * The shapes that a screen of Mira passed in the nine reference apps (task 5554), each of which crashed or
 * printed JSON before the kit took it. A case here is a regression fence, and its name is free.
 */
export const KIT_SHAPE_CASES: Record<string, () => ReactElement> = {
  "KanbanBoard: columns that hold their own items, no onMove": () => (
    <b.KanbanBoard
      columns={LANES.map((l) => ({ ...l, items: CARDS.filter((c) => c.column === l.id) }))}
      renderCard={(c: { title: string }) => <span>{c.title}</span>}
    />
  ),
  "KanbanBoard: onMoveItem and the default card with a subtitle": () => (
    <b.KanbanBoard
      columns={[{ id: "a", title: "A", items: [{ id: 1, title: "Visit", subtitle: "Site", meta: "2026-11-04", assignee: "Asha Rao" }] }]}
      onMoveItem={noop}
    />
  ),
  "KanbanBoard: no columns and no items": () => <b.KanbanBoard onMove={noop} />,
  "CalendarMonth: events with a date, and the month as a Date": () => (
    <b.CalendarMonth events={[{ id: "v", title: "Visit", date: "2026-12-08" }, { id: "x", title: "No day" }]} month={new Date(2026, 11, 8)} onMonthChange={noop} today="2026-12-08" />
  ),
  "DataTable: money and numbers align right and format": () => (
    <b.DataTable columns={[{ key: "total", header: "Total" }, { key: "qty", header: "Qty" }, { key: "who", header: "Who" }]} data={[{ total: { minor: 125000, currency: "INR" }, qty: 4200, who: { name: "Asha" } }]} filterable={false} />
  ),
  "StatTile: money value": () => <b.StatTile label="Claimed" value={{ minor: 1250000000, currency: "INR" }} />,
  // STU-CF-R3: the names of shadcn and Tremor that the nine reference apps wrote.
  "AppShell: activeNav, onNavChange and pageTitle, nav items with value and badge": () => (
    <b.AppShell
      title="Hiring"
      pageTitle="Open roles"
      nav={[{ value: "overview", title: "Overview", icon: "LayoutDashboard", badge: 3 }, { id: "board", label: "Board" }]}
      activeNav="board"
      onNavChange={noop}
    >
      <p>Body</p>
    </b.AppShell>
  ),
  "AppShell: items and onNav": () => <b.AppShell items={[{ id: "a", label: "Surveys" }, { id: "b", label: "Wizard" }]} onNav={noop} />,
  "ViewSwitcher: options, value and onChange": () => (
    <b.ViewSwitcher value="table" onChange={noop} options={[{ id: "board", label: "Board", icon: "Kanban" }, { value: "table", title: "Table" }]} />
  ),
  "FilterBar: onSearch, a pick list with options, and a child control": () => (
    <b.FilterBar
      search="valve"
      onSearch={noop}
      filters={[
        { id: "stage", label: "Stage", value: "all", onChange: noop, options: [{ label: "All stages", value: "all" }, { label: "Open", value: "open" }] },
        { id: "status", label: "Status", value: "All", onChange: noop, options: ["All", "Draft"] },
      ]}
    >
      <b.Button size="sm">Export</b.Button>
    </b.FilterBar>
  ),
  "KanbanBoard: columns with cards, label and key, onCardClick": () => (
    <b.KanbanBoard
      columns={[{ key: "draft", label: "Draft", cards: [{ id: "s1", title: "SV-1", subtitle: "Site", meta: "2026-12-01" }] }, { id: "done", title: "Done", cards: [] }]}
      onCardClick={noop}
    />
  ),
  "KanbanBoard: cards with columnOf": () => (
    <b.KanbanBoard columns={LANES} cards={CARDS} columnOf={(c: { column: string }) => c.column} />
  ),
  "DataTable: rows, label, and a cell that takes the row": () => (
    <b.DataTable
      rows={[{ id: "r1", room: "Hall", area: 120 }]}
      columns={[{ key: "room", label: "Room", cell: (row: { room: string }) => <b>{row.room}</b> }, { key: "area", label: "Area" }]}
      onRowClick={noop}
    />
  ),
  "DataTable: accessorKey and a cell with row.original (TanStack)": () => (
    <b.DataTable
      data={[{ id: "r1", booking: "BK-1" }]}
      columns={[{ accessorKey: "booking", header: "Booking", cell: ({ row }: { row: { original: { booking: string } } }) => <b>{row.original.booking}</b> }]}
    />
  ),
  "EmptyState: actionLabel and onAction": () => <b.EmptyState icon="Inbox" title="No requests" description="Add one" actionLabel="New request" onAction={noop} />,
  "PageHeader: subtitle": () => <b.PageHeader title="Spares" subtitle="Stock and movements" />,
  "StatTile: hint": () => <b.StatTile label="Parts" value={12} hint="in 3 stores" />,
  "BarChartCard: index, categories and yKey": () => (
    <b.BarChartCard title="Spend" data={SERIES} index="month" categories={["spend"]} />
  ),
  "BarChartCard: categoryKey and yKey": () => <b.BarChartCard title="Spend" data={SERIES} categoryKey="month" yKey="spend" />,
  "AreaChartCard: yKey": () => <b.AreaChartCard title="Spend" data={SERIES} xKey="month" yKey="spend" />,
  "DonutChartCard: nameKey and valueKey": () => (
    <b.DonutChartCard title="By vendor" data={[{ vendor: "Acme", total: 60 }, { vendor: "Zed", total: 40 }]} nameKey="vendor" valueKey="total" />
  ),
  "Stepper: steps with title and no id, current as a place": () => (
    <b.Stepper steps={[{ title: "Site" }, { title: "Rooms", description: "Measure" }]} current={1} onStepClick={noop} />
  ),
  // STU-CF-R4: the names that round 3 found dropped in silence.
  "OverflowTip: text, self-closing": () => <b.OverflowTip text="Chipped wardrobe, third floor" className="max-w-[220px]" />,
  "Timeline: title, description and timestamp": () => (
    <b.Timeline items={[{ id: "r1", title: "Asha Rao", timestamp: "08 Dec, 10:15", description: "Sent a replacement" }, { id: "r2", author: "Ravi", date: "07 Dec", body: "Opened" }]} />
  ),
  "RecordPanel: onClose and no onOpenChange": () => <b.RecordPanel open onClose={noop} title="Quote" subtitle="part.stl" actions={<b.Button>Delete</b.Button>} />,
  "RecordPanel: no handler at all": () => <b.RecordPanel open title="Part" />,
  "CalendarMonth: date and onSelectDate, events with name and day": () => (
    <b.CalendarMonth date="2026-12-08" onSelectDate={noop} today="2026-12-08" events={[{ id: "v", name: "Visit", day: "2026-12-09", data: { id: 1 } }]} />
  ),
  "BarChartCard: indexKey and stacked": () => (
    <b.BarChartCard title="Cost" data={SERIES} indexKey="month" series={[{ key: "spend", label: "Spend" }, { key: "budget", label: "Budget" }]} stacked />
  ),
  "KanbanBoard: six stages": () => (
    <b.KanbanBoard
      columns={["New", "Open", "Waiting", "Resolved", "Closed", "Spam"].map((t) => ({ id: t.toLowerCase(), title: t, items: [{ id: t, title: `${t} ticket` }] }))}
    />
  ),
  "RecordPanel: actions for the footer": () => <b.RecordPanel open onOpenChange={noop} title="Shipment" subtitle="BK-1" actions={<b.Button>Save</b.Button>} />,
};
