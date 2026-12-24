/**
 * Fence of the studio kit (STU-CF-R1, task 5547): the parts of shadcn/ui in `@cc/ui/blocks`.
 *
 * The environment has no DOM, so a part draws to markup with `react-dom/server`, and each rule
 * that a click would run is a pure function that this file reads. The clicks themselves run in the
 * real frame in `e2e/studio-kit-parts.spec.ts`.
 */
import { readFileSync, readdirSync, existsSync } from "node:fs";
import path from "node:path";

import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import * as blocks from "@cc/ui/blocks";
import { COLOUR_LITERAL } from "../frameRuntime";
import { mergeInto } from "./cx";
import { filterRows, nextSort, pageCount, pageSlice, sortRows } from "./dataTableModel";
import { acceptsFile, filesFrom } from "./fileDropModel";
import { KIT_PART_NAMES } from "./partNames";
import { isDrawable, slotOf } from "./record";
import { collectOptions, SelectContent, SelectGroup, SelectItem, SelectLabel } from "./select";
import { FileFieldView, FileViewBody, deltaSign } from "./app";
import { NO_PICK_LINE, PREVIEW_FILE_LINE, pickInto, placeOf, sizeText, stateAfter, typeText, viewKind, type FileFieldState } from "./fileFieldModel";
import { eventsOn, monthGrid, shiftMonth, toDay } from "./calendarModel";
import { niceScale } from "./chartModel";
import { columnIds, holdKey, indexAt } from "./kanbanModel";
import { cellKind } from "./dataTableModel";
import { formatMoney, formatNumber } from "./format";
import { boardCards } from "./kanban";
import { resetKitPropReports } from "./kitProps";
import { KIT_SHAPE_CASES } from "./renderCases";
import { ToastProvider } from "@/components/ui/Toast";
import { createElement } from "react";

const {
  Alert, AlertDescription, AlertTitle, AppShell, Badge, Card, CardContent, CardHeader, CardTitle, DataTable, Dialog, DialogContent,
  DialogTitle, DialogTrigger, EmptyState, FileDrop, PageHeader, Progress, Select, SelectTrigger, SelectValue, StatTile, Tabs,
  TabsContent, TabsList, TabsTrigger, Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} = blocks;

const DIR = __dirname;
const SRC = path.resolve(DIR, "../../..");
const kitFiles = readdirSync(DIR).filter((f) => /\.tsx?$/.test(f) && !/\.test\.tsx?$/.test(f));

describe("the parts of the kit", () => {
  it("exports each shadcn-style part, and the list of names equals the entry", () => {
    for (const name of KIT_PART_NAMES) expect(typeof (blocks as Record<string, unknown>)[name], name).toBe("function");
    expect(new Set(KIT_PART_NAMES).size).toBe(KIT_PART_NAMES.length);
  });

  it("keeps every export that the kit had before", () => {
    for (const name of ["StudioStat", "StudioBlockState", "StudioDetail", "StudioForm", "StudioTable", "StudioBoard", "Button", "Input", "Textarea", "Checkbox", "Icon", "useToast", "Tabs"]) {
      expect(typeof (blocks as Record<string, unknown>)[name], name).toBe("function");
    }
  });

  it("writes no colour literal and no palette class, and imports parts of the app only", () => {
    const palette = /\b(?:bg|text|border|ring|fill|stroke)-(?:slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose|white|black)(?:-\d+)?\b/;
    for (const f of kitFiles) {
      const text = readFileSync(path.join(DIR, f), "utf8").replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:"'`\\])\/\/[^\n]*/g, "$1");
      expect(text.match(COLOUR_LITERAL), `${f} writes a colour literal`).toBeNull();
      expect(text.match(palette), `${f} writes a palette class`).toBeNull();
      for (const m of text.matchAll(/from "([^"]+)"/g)) {
        const spec = m[1];
        expect(spec, `${f} imports ${spec}`).not.toMatch(/^(next|lucide-react|@base-ui)/);
        if (spec.startsWith("@/")) {
          const base = path.join(SRC, spec.slice(2));
          const found = ["", ".ts", ".tsx", "/index.ts", "/index.tsx"].some((e) => existsSync(base + e));
          expect(found, `${f}: ${spec} is not a file of the app`).toBe(true);
          expect(base.includes(`${path.sep}studio${path.sep}kit`), `${f} imports itself by the alias`).toBe(false);
        }
      }
    }
  });
});

describe("DataTable rules", () => {
  const rows = [
    { name: "Bora", n: 10 },
    { name: "Asha", n: 2 },
    { name: "Chen", n: 33 },
    { name: "dev", n: null },
  ];

  it("sorts numbers by value and text by word, with a blank last either way, and keeps the order for a tie", () => {
    expect(sortRows(rows, { key: "n", dir: "asc" }).map((r) => r.n)).toEqual([2, 10, 33, null]);
    expect(sortRows(rows, { key: "n", dir: "desc" }).map((r) => r.n)).toEqual([33, 10, 2, null]);
    expect(sortRows(rows, { key: "name", dir: "asc" }).map((r) => r.name)).toEqual(["Asha", "Bora", "Chen", "dev"]);
    expect(sortRows(rows, null)).toEqual(rows);
    expect(sortRows([{ k: 1, i: "a" }, { k: 1, i: "b" }], { key: "k", dir: "desc" }).map((r) => r.i)).toEqual(["a", "b"]);
  });

  it("cycles a header: ascending, descending, none", () => {
    const a = nextSort(null, "n");
    expect(a).toEqual({ key: "n", dir: "asc" });
    const d = nextSort(a, "n");
    expect(d).toEqual({ key: "n", dir: "desc" });
    expect(nextSort(d, "n")).toBeNull();
    expect(nextSort(d, "name")).toEqual({ key: "name", dir: "asc" });
  });

  it("filters by every word, in any column, with no case", () => {
    expect(filterRows(rows, ["name"], "ch").map((r) => r.name)).toEqual(["Chen"]);
    expect(filterRows(rows, ["name", "n"], "a 2").map((r) => r.name)).toEqual(["Asha"]);
    expect(filterRows(rows, ["name"], "  ").length).toBe(4);
    expect(filterRows(rows, ["name"], "zzz")).toEqual([]);
  });

  it("pages the rows, and a page past the end reads as the last page", () => {
    const many = Array.from({ length: 25 }, (_, i) => ({ i }));
    expect(pageCount(25, 10)).toBe(3);
    expect(pageCount(0, 10)).toBe(1);
    expect(pageSlice(many, 0, 10).length).toBe(10);
    expect(pageSlice(many, 2, 10).map((r) => r.i)).toEqual([20, 21, 22, 23, 24]);
    expect(pageSlice(many, 9, 10).length).toBe(5);
  });

  it("draws the first page, the pager and the filter box", () => {
    const many = Array.from({ length: 25 }, (_, i) => ({ id: i, name: `Row ${i}` }));
    const html = renderToStaticMarkup(
      <DataTable columns={[{ key: "id", header: "No" }, { accessorKey: "name", header: "Name" }]} data={many} />,
    );
    expect((html.match(/<tr/g) ?? []).length).toBe(11);
    expect(html).toContain("Page 1 of 3");
    expect(html).toContain("1 to 10 of 25");
    // task 5761: the table's own filter box is opt-in, so a FilterBar search is the only search of a view.
    expect(html).not.toContain('aria-label="Filter rows"');
    expect(renderToStaticMarkup(<DataTable filterable columns={[{ key: "id" }]} data={many} />)).toContain('aria-label="Filter rows"');
    expect(renderToStaticMarkup(<DataTable searchable columns={[{ key: "id" }]} data={many} />)).toContain('aria-label="Filter rows"');
    expect(html).toContain("Row 9");
    expect(html).not.toContain("Row 10<");
    expect(renderToStaticMarkup(<DataTable columns={[{ key: "a" }]} data={[]} emptyText="Nothing yet" />)).toContain("Nothing yet");
  });

  it("marks a row that opens a record, so the end-of-build check can open one (task 6667)", () => {
    const rows = [{ id: 1 }, { id: 2 }];
    const open = renderToStaticMarkup(<DataTable columns={[{ key: "id" }]} data={rows} onRowClick={() => {}} />);
    expect((open.match(/data-cc-open="row"/g) ?? []).length).toBe(2);
    expect(renderToStaticMarkup(<DataTable columns={[{ key: "id" }]} data={rows} />)).not.toContain("data-cc-open");
    // The empty row opens nothing.
    expect(renderToStaticMarkup(<DataTable columns={[{ key: "id" }]} data={[]} onRowClick={() => {}} />)).not.toContain("data-cc-open");
  });
});

describe("FileDrop rules", () => {
  const f = (name: string, type: string) => ({ name, type });
  it("lets in the types that accept names, and every type when accept is empty", () => {
    expect(acceptsFile(f("a.CSV", ""), ".csv,.xlsx")).toBe(true);
    expect(acceptsFile(f("a.png", "image/png"), "image/*")).toBe(true);
    expect(acceptsFile(f("a.pdf", "application/pdf"), "image/*,.csv")).toBe(false);
    expect(acceptsFile(f("a.pdf", "application/pdf"), "application/pdf")).toBe(true);
    expect(acceptsFile(f("a.pdf", "application/pdf"))).toBe(true);
  });

  it("gives the File objects of a list, filtered, and the first one when it takes one", () => {
    const list = [f("a.csv", "text/csv"), f("b.png", "image/png"), f("c.csv", "text/csv")];
    expect(filesFrom(list, ".csv").map((x) => x.name)).toEqual(["a.csv", "c.csv"]);
    expect(filesFrom(list, ".csv", false).map((x) => x.name)).toEqual(["a.csv"]);
    expect(filesFrom(null)).toEqual([]);
  });

  it("hides the native input behind a button, and shows the words of the app", () => {
    const html = renderToStaticMarkup(<FileDrop accept=".csv" onFiles={() => {}} description="CSV only" />);
    expect(html).toMatch(/<input[^>]*type="file"[^>]*class="hidden"|<input[^>]*class="hidden"[^>]*type="file"/);
    expect(html).toContain("Choose files");
    expect(html).toContain("CSV only");
    expect(html).toContain('accept=".csv"');
  });
});

describe("Select, Dialog and Tabs", () => {
  it("reads the options of the Select parts, with groups and a disabled item", () => {
    const options = collectOptions(
      <SelectContent>
        <SelectItem value="a">Alpha</SelectItem>
        <SelectGroup>
          <SelectLabel>More</SelectLabel>
          <SelectItem value="b" disabled>
            Beta
          </SelectItem>
        </SelectGroup>
      </SelectContent>,
    );
    expect(options).toEqual([
      { value: "a", label: "Alpha", disabled: undefined, group: undefined },
      { value: "b", label: "Beta", disabled: true, group: "More" },
    ]);
  });

  it("draws the label of the picked value, or the placeholder", () => {
    const parts = (
      <>
        <SelectTrigger className="w-48">
          <SelectValue placeholder="Pick a stage" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="open">Open</SelectItem>
          <SelectItem value="won">Won</SelectItem>
        </SelectContent>
      </>
    );
    expect(renderToStaticMarkup(<Select value="won">{parts}</Select>)).toContain("Won");
    expect(renderToStaticMarkup(<Select>{parts}</Select>)).toContain("Pick a stage");
  });

  it("opens a Dialog from its trigger, and the trigger says so", () => {
    const body = (
      <>
        <DialogTrigger>Add</DialogTrigger>
        <DialogContent>
          <DialogTitle>Add a visit</DialogTitle>
        </DialogContent>
      </>
    );
    expect(renderToStaticMarkup(<Dialog>{body}</Dialog>)).toContain('aria-expanded="false"');
    expect(renderToStaticMarkup(<Dialog open>{body}</Dialog>)).toContain('aria-expanded="true"');
  });

  it("gives its props to the child with asChild, the child handler first", () => {
    const calls: string[] = [];
    const child = <button onClick={() => calls.push("child")}>x</button>;
    const merged = mergeInto(child, { onClick: () => calls.push("part"), "aria-expanded": true });
    (merged.props as { onClick: () => void }).onClick();
    expect(calls).toEqual(["child", "part"]);
    expect(renderToStaticMarkup(merged)).toContain('aria-expanded="true"');
  });

  it("keeps the data-driven Tabs, and draws the compositional parts", () => {
    const old = renderToStaticMarkup(<Tabs tabs={[{ id: "a", label: "Alpha" }, { id: "b", label: "Beta" }]} activeTab="b" onTabChange={() => {}} />);
    expect(old).toContain("Alpha");
    expect(old).toMatch(/aria-selected="true"[^>]*>(?:<[^>]+>)*Beta/);
    const html = renderToStaticMarkup(
      <Tabs defaultValue="b">
        <TabsList>
          <TabsTrigger value="a">Alpha</TabsTrigger>
          <TabsTrigger value="b">Beta</TabsTrigger>
        </TabsList>
        <TabsContent value="a">Panel A</TabsContent>
        <TabsContent value="b">Panel B</TabsContent>
      </Tabs>,
    );
    expect(html).toContain("Panel B");
    expect(html).not.toContain("Panel A");
    expect(html).toContain('role="tablist"');
  });
});

describe("the small parts", () => {
  it("draws a Card, a Table and an Alert with the tokens of the app", () => {
    const html = renderToStaticMarkup(
      <>
        <Card>
          <CardHeader>
            <CardTitle>Visits</CardTitle>
          </CardHeader>
          <CardContent>Body</CardContent>
        </Card>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Name</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            <TableRow>
              <TableCell>Asha</TableCell>
            </TableRow>
          </TableBody>
        </Table>
        <Alert variant="destructive">
          <AlertTitle>Failed</AlertTitle>
          <AlertDescription>Try again</AlertDescription>
        </Alert>
      </>,
    );
    expect(html).toContain("bg-card");
    expect(html).toContain("<th");
    expect(html).toContain('role="alert"');
    expect(html).toContain("text-destructive");
  });

  it("gives each Badge variant its own tone", () => {
    const out = (["default", "secondary", "outline", "destructive", "success", "warning"] as const).map((v) =>
      renderToStaticMarkup(<Badge variant={v}>x</Badge>),
    );
    expect(new Set(out).size).toBe(6);
    expect(out[3]).toContain("text-destructive");
    expect(out[4]).toContain("text-success");
    expect(out[5]).toContain("text-warning");
  });

  it("draws the app parts: a shell with a page list, a header, a tile and an empty state", () => {
    const html = renderToStaticMarkup(
      <AppShell title="Visits" nav={[{ id: "home", label: "Home", icon: "Home" }, { id: "files", label: "Files" }]} actions={<span>act</span>}>
        {(active: string) => (
          <>
            <PageHeader title={`Page ${active}`} description="About" />
            <StatTile label="Total" value={12} delta="+4%" deltaLabel="vs last week" />
            <EmptyState title="No visits" description="Add one" />
            <Progress value={40} />
          </>
        )}
      </AppShell>,
    );
    expect(html).toContain("Page home");
    expect(html).toContain("Files");
    expect(html).toContain('aria-label="Visits"');
    expect(html).toContain("vs last week");
    expect(html).toContain("No visits");
    expect(html).toContain('aria-valuenow="40"');
  });

  it("reads the sign of a change", () => {
    expect([deltaSign(4), deltaSign("-3%"), deltaSign("+12%"), deltaSign(0), deltaSign(undefined)]).toEqual([1, -1, 1, 0, null]);
  });
});

describe("the app patterns of the kit (KIT2)", () => {
  const { KanbanBoard, CalendarMonth, BarChartCard, LineChartCard, AreaChartCard, DonutChartCard, Timeline, Stepper, ViewSwitcher, FilterBar, chartTheme } = blocks;
  const cols = ["todo", "doing", "done"];

  it("moves a card with the keyboard: lift, arrows, drop, cancel", () => {
    const size = (c: string) => ({ todo: 1, doing: 2, done: 0 })[c] ?? 0;
    const card = { id: "a", col: "todo", index: 1 };
    const lift = holdKey(null, " ", card, cols, size);
    expect(lift.hold).toEqual({ id: "a", from: "todo", col: "todo", index: 1 });
    const right = holdKey(lift.hold, "ArrowRight", card, cols, size);
    expect(right.hold).toMatchObject({ col: "doing", index: 1 });
    const far = holdKey(holdKey(right.hold, "ArrowRight", card, cols, size).hold, "ArrowRight", card, cols, size);
    expect(far.hold).toMatchObject({ col: "done", index: 0 });
    expect(holdKey(far.hold, "ArrowRight", card, cols, size).hold).toMatchObject({ col: "done" });
    expect(holdKey(right.hold, "ArrowDown", card, cols, size).hold).toMatchObject({ index: 2 });
    expect(holdKey(right.hold, "ArrowDown", card, cols, size).hold).toMatchObject({ index: 2 });
    expect(holdKey(holdKey(right.hold, "ArrowDown", card, cols, size).hold, "ArrowDown", card, cols, size).hold).toMatchObject({ index: 2 });
    expect(holdKey(right.hold, " ", card, cols, size).drop).toEqual({ id: "a", to: "doing", index: 1 });
    expect(holdKey(right.hold, "Enter", card, cols, size).drop).toEqual({ id: "a", to: "doing", index: 1 });
    expect(holdKey(right.hold, "Escape", card, cols, size)).toMatchObject({ cancelled: true, hold: null });
    // Back where it began: no drop.
    expect(holdKey(lift.hold, " ", card, cols, size).drop).toBeUndefined();
    expect(holdKey(null, "ArrowRight", card, cols, size).handled).toBe(false);
  });

  it("finds the place of a pointer among the cards of a column", () => {
    expect([indexAt(5, [10, 30, 50]), indexAt(35, [10, 30, 50]), indexAt(99, [10, 30, 50]), indexAt(1, [])]).toEqual([0, 2, 3, 0]);
    expect(columnIds(["a", "b", "c"], ["x", "y", "x"], "x", "a")).toEqual(["c"]);
  });

  it("draws a board with a header, a count and a default card in each lane", () => {
    const items = [
      { id: 1, title: "Valves", stage: "todo", chips: ["Urgent"], assignee: "Asha Rao" },
      { id: 2, title: "Pumps", stage: "todo" },
      { id: 3, title: "Seals", stage: "done" },
    ];
    const html = renderToStaticMarkup(
      <KanbanBoard
        columns={[{ id: "todo", title: "To do", tone: "blue" }, { id: "doing", title: "Doing", tone: "amber" }, { id: "done", title: "Done", tone: "green" }]}
        items={items}
        columnOf={(i) => i.stage}
        onMove={() => {}}
      />,
    );
    for (const w of ["To do", "Doing", "Done", "Valves", "Pumps", "Seals", "Urgent", "AR", "No cards"]) expect(html, w).toContain(w);
    expect(html).toContain("bg-info");
    expect(html).toContain("bg-warning");
    expect(html).toContain("bg-success");
    // Task 6667: a board with no click opens no record, so no card carries the mark of the check.
    expect(html).not.toContain("data-cc-open");
    const open = renderToStaticMarkup(
      <KanbanBoard columns={[{ id: "todo", title: "To do" }, { id: "done", title: "Done" }]} items={items} columnOf={(i) => i.stage} onItemClick={() => {}} />,
    );
    expect((open.match(/data-cc-open="card"/g) ?? []).length).toBe(3);
  });

  it("builds the weeks of a month and finds the events of a day", () => {
    const grid = monthGrid(2026, 11, 1);
    expect(grid.length).toBe(5);
    expect(grid[0][0].day).toBe(20261130);
    expect(grid[0][1]).toEqual({ day: 20261201, inMonth: true });
    expect(grid.every((w) => w.length === 7)).toBe(true);
    expect(monthGrid(2026, 11, 0)[0][0].day).toBe(20261129);
    expect(shiftMonth(2026, 11, 1)).toEqual({ year: 2027, month: 0 });
    expect(shiftMonth(2026, 0, -1)).toEqual({ year: 2025, month: 11 });
    expect(toDay("2026-12-24T10:00:00Z")).toBe(20261224);
    const ev = [{ id: 1, title: "A", start: "2026-12-02", end: "2026-12-04" }, { id: 2, title: "B", start: "2026-12-03" }];
    expect(eventsOn(ev, 20261203).map((e) => e.id)).toEqual([1, 2]);
    expect(eventsOn(ev, 20261205)).toEqual([]);
  });

  it("shows the right month, marks today and lists the events", () => {
    const html = renderToStaticMarkup(
      <CalendarMonth today="2026-12-07" events={[{ id: 1, title: "Steel delivery", start: "2026-12-10", tone: "green" }]} />,
    );
    expect(html).toContain("December 2026");
    expect(html).toContain('aria-current="date"');
    expect(html).toContain('data-day="2026-12-07"');
    expect(html).toContain("Steel delivery");
    expect(html).toContain("bg-primary");
    const next = renderToStaticMarkup(<CalendarMonth today="2026-12-07" defaultMonth={{ year: 2027, month: 0 }} events={[]} />);
    expect(next).toContain("January 2027");
  });

  it("draws each chart card with its title, a legend and the number format of the app", () => {
    const data = [{ month: "Jan", spend: 120000, budget: 150000 }, { month: "Feb", spend: 2500000, budget: 3000000 }];
    for (const Chart of [BarChartCard, LineChartCard, AreaChartCard]) {
      const html = renderToStaticMarkup(<Chart title="Spend" xKey="month" data={data} />);
      expect(html).toContain("Spend");
      expect(html).toContain("var(--primary)");
      expect(html).toContain("var(--warning)");
      expect(html).toContain("spend");
    }
    const bar = renderToStaticMarkup(<BarChartCard title="Spend" xKey="month" data={data} />);
    expect(bar).toMatch(/\d (L|Cr)/);
    const donut = renderToStaticMarkup(<DonutChartCard title="By vendor" data={[{ name: "Acme", value: 300000 }, { name: "Bolt", value: 100000 }]} />);
    expect(donut).toContain("Acme");
    expect(donut).toContain("75%");
    expect(donut).toContain("4 L");
    expect(chartTheme().series[0]).toBe("var(--primary)");
    expect(chartTheme("international").format(1_500_000)).toBe("1.5M");
    expect(niceScale(87, 4)).toEqual({ max: 100, ticks: [0, 25, 50, 75, 100] });
  });

  it("draws a timeline, a stepper, a view bar and a filter bar", () => {
    expect(renderToStaticMarkup(<Timeline items={[{ id: 1, who: "Asha", what: "approved the request", when: "2 hours ago", icon: "Check" }]} />)).toContain("approved the request");
    const steps = renderToStaticMarkup(<Stepper steps={[{ id: "a", label: "Details" }, { id: "b", label: "Review" }]} current="b" />);
    expect(steps).toContain('aria-current="step"');
    expect(renderToStaticMarkup(<ViewSwitcher actions={<span>NEW</span>} />)).toContain("Calendar");
    const bar = renderToStaticMarkup(
      <FilterBar search="" onSearchChange={() => {}} filters={[{ id: "mine", label: "Mine", active: true }]} sort={{ options: [{ id: "due", label: "Due date" }], value: "due", onChange: () => {} }} actions={<span>NEW</span>} />,
    );
    expect(bar).toContain('aria-pressed="true"');
    expect(bar).toContain("Sort: Due date");
    expect(bar).toContain("NEW");
  });
});

describe("money and numbers (task 5554, K3)", () => {
  const nb = (t: string) => t.replace(/ /g, " ");

  it("formats the money shape of the store, and a plain number, in rupees with lakh and crore", () => {
    expect(formatMoney({ minor: 125000, currency: "INR" })).toBe("₹1,250");
    expect(nb(formatMoney({ minor: 12500000, currency: "INR" }))).toBe("₹1.25 L");
    expect(nb(formatMoney({ minor: 1250000000, currency: "INR" }))).toBe("₹1.25 Cr");
    expect(formatMoney(98000.5)).toBe("₹98,000.5".replace(".5", ".50"));
    expect(formatMoney({ minor: -50000, currency: "INR" })).toBe("-₹500");
    expect(formatMoney({ minor: 5000, currency: "JPY" })).toBe("¥5,000");
  });

  it("gives a blank for a value that is no money, and groups a number the Indian way", () => {
    expect(formatMoney(null)).toBe("");
    expect(formatMoney("abc")).toBe("");
    expect(formatNumber(undefined)).toBe("");
    expect(formatNumber(1234)).toBe("1,234");
    expect(nb(formatNumber(1234567))).toBe("12.3 L");
    expect(formatNumber(1234567, { compact: false })).toBe("12,34,567");
    expect(formatNumber(1234567, { system: "international" })).toBe("1.23M");
    expect(nb(formatMoney(1234567, { system: "indian", compact: true }))).toBe("₹12.3 L");
  });

  it("makes StatTile and DataTable print money by themselves, never JSON", () => {
    const tile = renderToStaticMarkup(<StatTile label="Claimed" value={{ minor: 12500000, currency: "INR" }} />);
    expect(tile).toContain("₹1.25");
    expect(tile).not.toContain("minor");
    const table = renderToStaticMarkup(
      <DataTable columns={[{ key: "amount", header: "Amount" }, { key: "who", header: "Who" }]} data={[{ amount: { minor: 125000, currency: "INR" }, who: { name: "Asha" } }]} />,
    );
    expect(table).toContain("₹1,250");
    expect(table).toContain("Asha");
    expect(table).not.toContain("minor");
  });
});

describe("DataTable columns (task 5554, K2)", () => {
  const rows = [{ id: "SUP-0001", email: "meera.krishnamurthy@examplecorp.com", amount: { minor: 100, currency: "INR" }, qty: 3, due: "2026-11-04", note: "A long note with many words in it" }];

  it("reads what a column holds", () => {
    expect(cellKind([null, 12])).toBe("number");
    expect(cellKind([{ minor: 1, currency: "INR" }])).toBe("money");
    expect(cellKind(["2026-11-04"])).toBe("date");
    expect(cellKind(["2026-11-04T09:30:00Z"])).toBe("date");
    expect(cellKind(["SUP-0001"])).toBe("id");
    expect(cellKind(["A long note with many words"])).toBe("text");
    expect(cellKind([])).toBe("text");
  });

  it("sets a width and a minimum width on the header, and aligns number and money right by themselves", () => {
    const html = renderToStaticMarkup(
      <DataTable
        filterable={false}
        columns={[{ key: "id", header: "Id", width: 120, minWidth: "6rem" }, { key: "amount", header: "Amount" }, { key: "qty", header: "Qty" }, { key: "note", header: "Note" }]}
        data={rows}
      />,
    );
    expect(html).toContain("width:120px;min-width:6rem");
    expect((html.match(/text-right/g) ?? []).length).toBeGreaterThanOrEqual(4);
    expect(html).toMatch(/<td[^>]*whitespace-nowrap[^>]*>SUP-0001</);
    expect(html).not.toMatch(/<td[^>]*whitespace-nowrap[^>]*>A long note/);
  });

  it("truncates a long text with an ellipsis, and keeps the date and the id on one line", () => {
    const html = renderToStaticMarkup(
      <DataTable filterable={false} columns={[{ key: "email", header: "Email", truncate: true, width: 160 }, { key: "due", header: "Due" }]} data={rows} />,
    );
    expect(html).toMatch(/<td[^>]*max-width:160px[^>]*><span[^>]*truncate[^>]*>meera\.krishnamurthy@examplecorp\.com/);
    expect(html).toMatch(/<td[^>]*whitespace-nowrap[^>]*>2026-11-04</);
    // The box of the table scrolls on a narrow screen.
    expect(html).toContain("overflow-x-auto");
  });

  it("gives the Table part the same truncate and no-wrap rules", () => {
    const html = renderToStaticMarkup(
      <table><tbody><tr><TableCell truncate>meera@examplecorp.com</TableCell><TableCell>SUP-0001</TableCell><TableCell>two words</TableCell></tr></tbody></table>,
    );
    expect(html).toMatch(/<td[^>]*max-w-\[20rem\][^>]*><span[^>]*truncate/);
    expect(html).toMatch(/<td[^>]*whitespace-nowrap[^>]*>SUP-0001</);
    expect(html).not.toMatch(/<td[^>]*whitespace-nowrap[^>]*>two words/);
  });
});

describe("AppShell and KanbanBoard answer the width of their box (task 5554, K4 and K5)", () => {
  it("lays out the AppShell by container width, from 40rem, and not by the width of the screen", () => {
    const html = renderToStaticMarkup(<AppShell nav={[{ id: "a", label: "A" }]}>x</AppShell>);
    expect(html).toContain("@container");
    expect(html).toContain("@[40rem]:flex-row");
    expect(html).toContain("@[40rem]:w-56");
    expect(html).not.toContain("md:flex-row");
  });

  it("reads the cards of each lane from `items`, and the lane from where a card sits", () => {
    const a = { id: 1 };
    const b = { id: 2 };
    const got = boardCards([{ id: "x", title: "X", items: [a] }, { id: "y", title: "Y", items: [b] }], undefined, undefined);
    expect(got.items).toEqual([a, b]);
    expect(got.columnOf(b)).toBe("y");
    const own = boardCards([{ id: "x", title: "X" }], [a], () => "x");
    expect(own.columnOf(a)).toBe("x");
    expect(boardCards([], undefined, undefined).items).toEqual([]);
  });

  it("gives each lane a least width and lets the board scroll inside its box, with every lane whole", () => {
    const html = renderToStaticMarkup(
      <blocks.KanbanBoard columns={[{ id: "a", title: "A", items: [{ id: 1, title: "Visit", subtitle: "Site", meta: "Due 6 Nov 2026" }] }]} />,
    );
    expect(html).toContain("overflow-x-auto");
    expect(html).toContain("min-w-[12rem]");
    expect(html).toContain("max-w-full");
    expect(html).toContain("Due 6 Nov 2026");
  });
});

describe("DataTable scrolls inside its own box (task 5761)", () => {
  it("lets the table shrink to its box, and keeps the scroller inside a clipped frame", () => {
    const html = renderToStaticMarkup(<DataTable columns={[{ key: "a" }, { key: "b" }]} data={[{ a: 1, b: 2 }]} />);
    expect(html).toContain("min-w-0 max-w-full");
    expect(html).toContain("data-table-box");
    expect(html).toContain("overflow-x-auto");
  });

  const pinned = (columns: object[]) => (renderToStaticMarkup(<DataTable columns={columns as never} data={[{ a: 1 }]} />).match(/sticky right-0/g) ?? []).length;
  const cell = () => <b>x</b>;

  it("pins the last column when it says it is the action column (header, key or pin)", () => {
    expect(pinned([{ key: "a", header: "A" }, { header: "Actions", cell }])).toBe(2);
    expect(pinned([{ key: "a", header: "A" }, { header: "action", cell }])).toBe(2);
    expect(pinned([{ key: "a", header: "A" }, { key: "actions", cell }])).toBe(2);
    expect(pinned([{ key: "a", header: "A" }, { key: "go", header: "Go", pin: "end", cell }])).toBe(2);
  });

  it("does not pin a leading empty-header column, a middle one, or a last column that does not say so", () => {
    expect(pinned([{ header: "", cell }, { key: "a", header: "A" }])).toBe(0);
    expect(pinned([{ key: "a", header: "A" }, { key: "actions", cell }, { key: "b", header: "B" }])).toBe(0);
    expect(pinned([{ key: "a", header: "A" }, { key: "b", header: "B", cell }])).toBe(0);
    expect(pinned([{ key: "a", header: "A" }, { header: "", cell }])).toBe(0);
  });

  it("gives the pinned cell the hover tint of its row", () => {
    const html = renderToStaticMarkup(<DataTable columns={[{ key: "a" }, { key: "actions", cell }]} data={[{ a: 1 }]} />);
    expect(html).toContain("group/row");
    expect(html).toContain("group-hover/row:bg-secondary");
  });

  it("turns the filter box on for searchPlaceholder, and keeps filterable={false} off", () => {
    const on = renderToStaticMarkup(<DataTable searchPlaceholder="Search visits" columns={[{ key: "a" }]} data={[{ a: 1 }]} />);
    expect(on).toContain('placeholder="Search visits"');
    const off = renderToStaticMarkup(<DataTable filterable={false} searchPlaceholder="Search visits" columns={[{ key: "a" }]} data={[{ a: 1 }]} />);
    expect(off).not.toContain("Search visits");
  });

  it("keeps main's filter box in a live frame of an org off the code-first fact", () => {
    const g = globalThis as { window?: unknown };
    const had = "window" in g;
    const before = g.window;
    const draw = (cc: object) => {
      g.window = { cc };
      return renderToStaticMarkup(<DataTable columns={[{ key: "a" }]} data={[{ a: 1 }]} />);
    };
    try {
      expect(draw({ door: {} })).toContain('aria-label="Filter rows"');
      expect(draw({ door: {}, me: { email: "", name: "" } })).not.toContain('aria-label="Filter rows"');
    } finally {
      if (had) g.window = before;
      else delete g.window;
    }
  });

  it("every DataTable of the examples and the gallery either has a FilterBar or sets filterable", () => {
    const root = path.resolve(SRC, "../../..");
    const files = [
      path.join(SRC, "lib/studio/kitGalleryFixture.tsx"),
      path.join(root, "packages/acb_playbook/acb_playbook/studio_examples/field-visits/screens/visits/index.tsx"),
    ];
    for (const f of files) expect(readFileSync(f, "utf8"), f).toMatch(/<DataTable[\s\S]{0,120}?\sfilterable\s/);
  });
});

describe("AppShell draws the page label once (task 5761)", () => {
  const nav = [{ id: "q", label: "Priority queue" }, { id: "b", label: "Board" }];
  const count = (html: string, word: string) => html.split(word).length - 1;

  it("leaves a title that repeats the page label out of the sidebar", () => {
    const html = renderToStaticMarkup(<AppShell title="Priority queue" nav={nav}>x</AppShell>);
    // One nav row and one header. No third copy as the shell title.
    expect(count(html, ">Priority queue<")).toBe(2);
    expect(html).not.toContain("font-semibold text-foreground\">Priority queue");
    expect(html).toMatch(/<h2[^>]*>Priority queue<\/h2>/);
  });

  it("leaves such a title out on EACH page, so the list does not move when the page changes", () => {
    const html = renderToStaticMarkup(<AppShell title="Priority queue" nav={nav} active="b" onNavigate={() => undefined}>x</AppShell>);
    expect(html).not.toContain("font-semibold text-foreground\">Priority queue");
  });

  it("marks each nav item with the page name, for the view walk, and marks the open page", () => {
    const html = renderToStaticMarkup(<AppShell title="Support desk" nav={nav}>x</AppShell>);
    expect(html).toContain('data-cc-view="Priority queue"');
    expect(html).toContain('data-cc-view="Board"');
    expect(html).toMatch(/data-cc-selected="true"[^>]*>|data-cc-view="Priority queue"[^>]*data-cc-selected="true"|data-cc-selected="true"[^>]*data-cc-view="Priority queue"/);
    expect((html.match(/data-cc-view=/g) ?? []).length).toBe(2);
  });

  it("keeps an app name that differs from the page label", () => {
    const html = renderToStaticMarkup(<AppShell title="Support desk" nav={nav}>x</AppShell>);
    expect(html).toContain("Support desk</div>");
    expect(html).toMatch(/<h2[^>]*>Priority queue<\/h2>/);
  });
});

describe("KanbanBoard cue and card (task 5761, STU-R4-FIX)", () => {
  it("draws the more-stages cue in its own row, and never on top of a lane title", () => {
    const text = readFileSync(path.join(DIR, "kanban.tsx"), "utf8");
    expect(text).toContain("data-kanban-cue");
    // The old cue was an absolute chip at the top right of the board, over the next lane title.
    expect(text).not.toMatch(/absolute right-1 top-1/);
    expect(text).not.toMatch(/absolute left-1 top-1/);
  });

  it("gives the card title, subtitle, meta and chips a tooltip, and wraps the chip row", () => {
    const html = renderToStaticMarkup(
      <blocks.KanbanBoard
        columns={[{ id: "a", title: "A", items: [{ id: 1, title: "Teak dining table for the showroom", subtitle: "Showroom", meta: "Due 2026-12-22", chips: ["Manager approval"], assignee: "Asha Rao" }] }]}
      />,
    );
    expect(html).toContain('title="Teak dining table for the showroom"');
    expect(html).toContain('title="Due 2026-12-22"');
    expect(html).toContain('title="Manager approval"');
    expect(html).toMatch(/flex-wrap items-center justify-between/);
    expect(html).toMatch(/<span title="Manager approval"[^>]*truncate/);
  });
});

describe("the prop names of Mira (STU-CF-R3, task 5554)", () => {
  const draw = (node: React.ReactElement) => renderToStaticMarkup(createElement(ToastProvider, null, node));

  it("useToast returns toast(), and it takes a text and an object", () => {
    function Hook() {
      const { toast, show, promise } = blocks.useToast();
      toast("Saved");
      toast({ title: "No", description: "Try again", variant: "destructive" });
      toast({ description: "Only a description" });
      return createElement("span", null, [typeof toast, typeof show, typeof promise].join(","));
    }
    expect(draw(createElement(Hook))).toContain("function,function,function");
  });

  it("logs an unknown prop once for each part and name, and names the fix", () => {
    resetKitPropReports();
    const spy = vi.spyOn(console, "error").mockImplementation(() => undefined);
    try {
      const Board = blocks.KanbanBoard as unknown as (p: Record<string, unknown>) => React.ReactElement;
      draw(createElement(Board, { lanes: [], "data-x": 1, "aria-label": "b", className: "c" }));
      draw(createElement(Board, { lanes: [] }));
      draw(createElement(blocks.DataTable, { columns: [], data: [], bogus: 1 } as never));
      const lines = spy.mock.calls.map((c) => String(c[0]));
      expect(lines).toHaveLength(2);
      expect(lines[0]).toBe('KanbanBoard: unknown prop "lanes". Use columns (an array of {id, title, items}).');
      expect(lines[1]).toContain('DataTable: unknown prop "bogus"');
    } finally {
      spy.mockRestore();
    }
  });

  it("logs an unknown item key once for each part and key, and names the fix", () => {
    resetKitPropReports();
    const spy = vi.spyOn(console, "error").mockImplementation(() => undefined);
    try {
      const items = [{ id: 1, what: "Sent", at: "10:00" }, { id: 2, what: "Opened", at: "11:00" }];
      draw(createElement(blocks.Timeline, { items } as never));
      draw(createElement(blocks.Timeline, { items } as never));
      draw(createElement(blocks.KanbanBoard, { columns: [{ id: "a", title: "A", weight: 3 }] } as never));
      draw(createElement(blocks.DataTable, { columns: [{ key: "a", header: "A", frozen: true }], data: [] } as never));
      draw(createElement(blocks.ViewSwitcher, { views: [{ id: "a", label: "A", badge: 2 }] } as never));
      draw(createElement(blocks.AppShell, { nav: [{ id: "a", label: "A", href: "/a" }] } as never));
      draw(createElement(blocks.CalendarMonth, { events: [{ id: "a", title: "A", date: "2026-12-08", room: 3 }] } as never));
      const lines = spy.mock.calls.map((c) => String(c[0]));
      expect(lines).toEqual([
        'Timeline: unknown item key "at". Use {id, who?, what, when, detail?, icon?, tone?}.',
        'KanbanBoard: unknown item key "weight". Use {id, title, tone?, items?}.',
        'DataTable: unknown item key "frozen". Use {key, header, cell?, align?, width?, minWidth?, truncate?}.',
        'ViewSwitcher: unknown item key "badge". Use {id, label, icon?, count?}.',
        'AppShell: unknown item key "href". Use {id, label, icon?, meta?}.',
        'CalendarMonth: unknown item key "room". Use {id, title, date, end?, tone?}. Keep your own record in `data`.',
      ]);
    } finally {
      spy.mockRestore();
    }
  });

  it("maps the item keys that Mira writes, and logs nothing", () => {
    resetKitPropReports();
    const spy = vi.spyOn(console, "error").mockImplementation(() => undefined);
    try {
      const line = draw(
        createElement(blocks.Timeline, {
          items: [{ id: "r1", title: "Replied", timestamp: "08 Dec, 10:15", description: "Replacement sent", author: "Asha" }],
        } as never),
      );
      expect(line).toContain("Asha");
      expect(line).toContain("Replied");
      expect(line).toContain("08 Dec, 10:15");
      expect(line).toContain("Replacement sent");
      const tip = draw(createElement(blocks.OverflowTip, { text: "Chipped wardrobe" } as never));
      expect(tip).toContain("Chipped wardrobe");
      const cal = draw(createElement(blocks.CalendarMonth, { date: "2026-12-08", onSelectDate: () => undefined, events: [{ id: 1, name: "Visit", day: "2026-12-09" }] } as never));
      expect(cal).toContain("December 2026");
      expect(cal).toContain("Visit");
      expect(cal).toContain('data-chosen=""');
      const bar = draw(createElement(blocks.BarChartCard, { title: "Cost", data: [{ m: "Jan", a: 1 }], indexKey: "m", stacked: true } as never));
      expect(bar).toContain("Cost");
      expect(spy).not.toHaveBeenCalled();
    } finally {
      spy.mockRestore();
    }
  });

  it("RecordPanel takes onClose, and closes itself when it has no handler", () => {
    resetKitPropReports();
    const spy = vi.spyOn(console, "error").mockImplementation(() => undefined);
    try {
      draw(createElement(blocks.RecordPanel, { open: true, onClose: () => undefined, title: "Quote" } as never));
      draw(createElement(blocks.RecordPanel, { open: true, title: "Bare" } as never));
      expect(spy).not.toHaveBeenCalled();
    } finally {
      spy.mockRestore();
    }
  });

  it("every shape case draws with no console.error", () => {
    resetKitPropReports();
    const spy = vi.spyOn(console, "error").mockImplementation(() => undefined);
    try {
      for (const [name, make] of Object.entries(KIT_SHAPE_CASES)) draw(make());
      expect(spy.mock.calls.map((c) => String(c[0]))).toEqual([]);
    } finally {
      spy.mockRestore();
    }
  });

  it("does not log for an alias, for className, children, style, id, aria-* and data-*", () => {
    resetKitPropReports();
    const spy = vi.spyOn(console, "error").mockImplementation(() => undefined);
    try {
      draw(createElement(blocks.ViewSwitcher, { options: [{ id: "a", label: "A" }], onChange: () => undefined, value: "a", className: "x", id: "v", "data-k": "1", "aria-label": "views" } as never));
      draw(createElement(blocks.DataTable, { rows: [], columns: [], style: {}, "data-k": "1" } as never));
      expect(spy).not.toHaveBeenCalled();
    } finally {
      spy.mockRestore();
    }
  });

  it("shows the options of a ViewSwitcher, the rows of a DataTable and the cards of a board", () => {
    const views = draw(createElement(blocks.ViewSwitcher, { options: [{ id: "x", label: "By status" }, { id: "y", label: "List" }] } as never));
    expect(views).toContain("By status");
    expect(views).toContain("List");
    expect(views).not.toContain("Calendar");
    const table = draw(createElement(blocks.DataTable, { rows: [{ n: "Hall" }], columns: [{ key: "n", label: "Room" }] } as never));
    expect(table).toContain("Hall");
    expect(table).toContain("Room");
    const board = draw(createElement(blocks.KanbanBoard, { columns: [{ id: "a", title: "Draft", cards: [{ id: 1, title: "SV-1" }] }] } as never));
    expect(board).toContain("SV-1");
  });

  it("calls onNav and onNavChange as onNavigate, and shows badge as meta", () => {
    const html = draw(createElement(blocks.AppShell, { nav: [{ value: "a", title: "Surveys", badge: 5 }], activeNav: "a", onNav: () => undefined, pageTitle: "All surveys" } as never));
    expect(html).toContain("Surveys");
    expect(html).toContain("All surveys");
    expect(html).toContain(">5<");
  });
});

describe("the data helpers (STU-CF-R3)", () => {
  const { linkId, linkIds, sameLink, moneyValue } = blocks;
  it("linkId reads each shape of a link", () => {
    expect([linkId("u1"), linkId({ id: "u2" }), linkId([{ id: "u3" }, { id: "u4" }]), linkId(null), linkId(undefined), linkId([]), linkId("")]).toEqual(["u1", "u2", "u3", null, null, null, null]);
  });
  it("linkIds returns every id", () => {
    expect(linkIds([{ id: "a" }, "b", null])).toEqual(["a", "b"]);
    expect(linkIds({ id: "c" })).toEqual(["c"]);
    expect(linkIds(null)).toEqual([]);
  });
  it("sameLink matches two shapes, and never two empty links", () => {
    expect(sameLink({ id: "a" }, "a")).toBe(true);
    expect(sameLink([{ id: "a" }], { id: "a" })).toBe(true);
    expect(sameLink({ id: "a" }, { id: "b" })).toBe(false);
    expect(sameLink(null, null)).toBe(false);
  });
  it("moneyValue gives major units, and formatMoney takes the same inputs", () => {
    expect(moneyValue({ minor: 125050, currency: "INR" })).toBe(1250.5);
    expect(moneyValue({ minor: 500, currency: "JPY" })).toBe(500);
    expect(moneyValue(12)).toBe(12);
    expect(moneyValue("1,250.5")).toBe(1250.5);
    expect(moneyValue("abc")).toBe(0);
    expect(moneyValue(null)).toBe(0);
    expect(formatMoney("1250")).toBe(formatMoney(1250));
    expect(formatMoney({ minor: 125000, currency: "INR" })).toBe(formatMoney(1250));
    expect(formatMoney(1250, "INR")).toBe(formatMoney(1250));
  });
});

// STU-FILE Q10 (slice 8, task 5776). FileField asks the door to pick a file and gives {id}. FileView reads the file
// through the door. Mutations, each run once (2026-12-09): drop the preview line of `FileFieldView` -> "in the
// preview, the field shows the thumbnail and the preview sentence" turns red. Call `onChange` with a null id ->
// "gives {id} of an upload" turns red. Draw a PDF as an image -> "draws a PDF as its name and a Download button" turns red.
describe("FileField and FileView (STU-FILE Q10)", () => {
  const FID = "0b9f1c2e-6a4d-4e8f-9b1a-2c3d4e5f6a7b";
  const doorWith = (extra: Record<string, unknown>) => ({ scope: "t", read: async () => [], run: async () => ({ ok: false }), ...extra }) as never;

  it("pickInto calls door.pickFile at once, and maps the answer, a cancel and a refusal", async () => {
    const asked: unknown[] = [];
    const picked = { id: FID, name: "r.jpg", mime: "image/jpeg", size: 2_100_000, preview: null };
    const p = pickInto(doorWith({ pickFile: (r: unknown) => { asked.push(r); return Promise.resolve(picked); } }), { object: "expense", field: "receipt" });
    // No wait ran before the call: the click of the member still holds.
    expect(asked).toEqual([{ object: "expense", field: "receipt" }]);
    expect(await p).toEqual({ kind: "picked", file: picked });
    expect(await pickInto(doorWith({ pickFile: async () => null }), { object: "e", field: "f" })).toEqual({ kind: "idle" });
    expect(await pickInto(doorWith({ pickFile: async () => { throw new Error("A file is at most 15 MB."); } }), { object: "e", field: "f" }))
      .toEqual({ kind: "error", message: "A file is at most 15 MB." });
  });

  it("gives {id} of an upload to onChange, and nothing for a preview pick", async () => {
    const { FileField } = blocks;
    // The part calls `pickInto` from its button. The rule of the answer is the same one: only a real id is a value.
    const saved = { id: FID, name: "r.jpg", mime: "image/jpeg", size: 9, preview: null };
    const local = { ...saved, id: null };
    const seen: unknown[] = [];
    for (const file of [saved, local]) {
      const next = await pickInto(doorWith({ pickFile: async () => file }), { object: "e", field: "f" });
      if (next.kind === "picked" && next.file.id) seen.push({ id: next.file.id });
    }
    expect(seen).toEqual([{ id: FID }]);
    const src = readFileSync(path.join(DIR, "app.tsx"), "utf8");
    expect(src).toMatch(/if \(next\.kind === "picked" && next\.file\.id\) onChange\?\.\(\{ id: next\.file\.id \}\);/);
    expect(typeof FileField).toBe("function");
  });

  // Review P2-3 of PR 4227. A file that the member picked belongs to one place and one value. The real browser case is
  // in e2e/studio-pick-file.spec.ts. Mutations (2026-12-10): give `state` back for each change -> red. Drop the
  // `stateAfter` line of `FileField` -> red.
  it("another record, field, object or value clears the picked file, and the value of the pick keeps it", () => {
    const picked: FileFieldState = { kind: "picked", file: { id: FID, name: "r.jpg", mime: "image/jpeg", size: 9, preview: null } };
    const local: FileFieldState = { kind: "picked", file: { ...picked.file, id: null } };
    const idle = { kind: "idle" };
    const at = (record: string | undefined, given: string | null, field = "receipt", object = "expense") => placeOf(object, field, record, given);
    // The screen keeps what onChange gave it, then clears it.
    expect(stateAfter(picked, at("r1", null), at("r1", FID))).toBe(picked);
    expect(stateAfter(picked, at("r1", FID), at("r1", null))).toEqual(idle);
    expect(stateAfter(picked, at("r1", FID), at("r1", "another"))).toEqual(idle);
    // Another record, with the same empty value. Then another field, and another object.
    expect(stateAfter(picked, at("r1", null), at("r2", null))).toEqual(idle);
    expect(stateAfter(picked, at("r1", FID), at("r2", FID))).toEqual(idle);
    expect(stateAfter(picked, at("r1", null), at("r1", null, "photo"))).toEqual(idle);
    expect(stateAfter(picked, at("r1", null), at("r1", null, "receipt", "visit"))).toEqual(idle);
    // A preview pick has no id, so a new value clears it. A refusal goes too.
    expect(stateAfter(local, at("r1", "old"), at("r1", null))).toEqual(idle);
    expect(stateAfter({ kind: "error", message: "No." }, at("r1", null), at("r1", "x"))).toEqual(idle);
    // A pick that runs goes on for a new value, and stops for another record. No change keeps the state.
    expect(stateAfter({ kind: "busy" }, at("r1", null), at("r1", "x"))).toEqual({ kind: "busy" });
    expect(stateAfter({ kind: "busy" }, at("r1", null), at("r2", null))).toEqual(idle);
    expect(stateAfter(picked, at(undefined, null), at(undefined, null))).toBe(picked);
    const src = readFileSync(path.join(DIR, "app.tsx"), "utf8");
    expect(src).toContain("const now = placeOf(object, field, record, linkId(value));");
    expect(src).toContain("setState(stateAfter(state, was, now));");
    // A pick that ends for a place that went gives no state and no onChange.
    expect(src).toMatch(/if \(showing\.current !== at\) return;\s*setState\(next\);/);
  });

  it("draws the field: a button with the label, and a door with no pick says so", () => {
    const { FileField } = blocks;
    const html = renderToStaticMarkup(
      <FileField door={doorWith({ pickFile: async () => null })} object="expense" field="receipt" label="Receipt" value={null} />,
    );
    expect(html).toContain("Receipt");
    expect(html).toContain("Choose a file");
    expect(html).not.toContain(NO_PICK_LINE);
    const none = renderToStaticMarkup(<FileField door={doorWith({})} object="expense" field="receipt" />);
    expect(none).toContain(NO_PICK_LINE);
    const held = renderToStaticMarkup(<FileField door={doorWith({ pickFile: async () => null })} object="expense" field="receipt" value={{ id: FID }} onChange={() => undefined} />);
    expect(held).toContain("A file is attached.");
    expect(held).toContain("Replace");
    expect(held).not.toContain(FID);
  });

  it("in the preview, the field shows the thumbnail and the preview sentence", () => {
    const file = { id: null, name: "site.jpg", mime: "image/jpeg", size: 48_213, preview: new ArrayBuffer(4) };
    const html = renderToStaticMarkup(
      <FileFieldView state={{ kind: "picked", file }} thumb="blob:x/1" has can disabled={false} onChoose={() => undefined} />,
    );
    expect(html).toContain('src="blob:x/1"');
    expect(html).toContain("site.jpg");
    expect(html).toContain("JPEG · 48 KB");
    expect(html).toContain(PREVIEW_FILE_LINE);
    const saved = renderToStaticMarkup(
      <FileFieldView state={{ kind: "picked", file: { ...file, id: FID } }} thumb={null} has can disabled={false} onChoose={() => undefined} />,
    );
    expect(saved).not.toContain(PREVIEW_FILE_LINE);
    expect(saved).not.toContain(FID);
  });

  it("FileView draws an image from its blob URL, and a PDF as its name and a Download button", () => {
    const png = { name: "site.png", mime: "image/png", size: 2_100_000, bytes: new ArrayBuffer(1) };
    const img = renderToStaticMarkup(<FileViewBody state={{ kind: "ready", file: png }} url="blob:x/2" canSave saving={false} onSave={() => undefined} />);
    expect(img).toContain('<img src="blob:x/2" alt="site.png"');
    expect(img).toContain("PNG · 2.1 MB");
    const pdf = { name: "proof.pdf", mime: "application/pdf", size: 9_900_000, bytes: new ArrayBuffer(1) };
    // The kind of the file decides: a PDF never draws in the frame, even with a URL.
    const doc = renderToStaticMarkup(<FileViewBody state={{ kind: "ready", file: pdf }} url="blob:x/3" canSave saving={false} onSave={() => undefined} />);
    expect(doc).not.toContain("<img");
    expect(doc).toContain("proof.pdf");
    expect(doc).toContain("Download");
    expect(doc).toContain("PDF · 9.9 MB");
    expect(renderToStaticMarkup(<FileViewBody state={{ kind: "none" }} url={null} canSave={false} saving={false} onSave={() => undefined} />)).toContain("No file.");
  });

  it("names the size and the type in plain words", () => {
    expect([sizeText(512), sizeText(48_213), sizeText(2_100_000), sizeText(10_000_000)]).toEqual(["512 B", "48 KB", "2.1 MB", "10.0 MB"]);
    expect([typeText("image/png"), typeText("image/jpeg"), typeText("application/pdf")]).toEqual(["PNG", "JPEG", "PDF"]);
    expect([viewKind("image/jpeg"), viewKind("image/png"), viewKind("application/pdf"), viewKind("image/svg+xml")]).toEqual(["image", "image", "document", "document"]);
  });
});

describe("task 6673: the kit Checkbox takes onCheckedChange, as the kit Switch does", () => {
  // Round 5: site-survey passed onCheckedChange to the app's checkbox, which reads only onChange, so no checklist box
  // could be ticked. Mutation: export the app's Checkbox from @cc/ui/blocks again -> red.
  type Handler = (e: { currentTarget: { checked: boolean } }) => void;
  const handlerOf = (el: unknown): Handler | undefined => (el as { props: { onChange?: Handler } }).props.onChange;
  it("calls onCheckedChange with the new value, and still calls onChange", () => {
    const seen: boolean[] = [];
    const onChange = vi.fn();
    const el = blocks.Checkbox({ checked: false, onCheckedChange: (v: boolean) => seen.push(v), onChange });
    handlerOf(el)?.({ currentTarget: { checked: true } });
    expect(seen).toEqual([true]);
    expect(onChange).toHaveBeenCalledTimes(1);
  });
  it("passes no handler when the screen gives none, so a read-only box stays one", () => {
    expect(handlerOf(blocks.Checkbox({ checked: true, readOnly: true }))).toBeUndefined();
  });
  it("maps shadcn's indeterminate to the dash, and a click from the dash reports true", () => {
    const seen: boolean[] = [];
    const el = blocks.Checkbox({ checked: "indeterminate", onCheckedChange: (v: boolean) => seen.push(v) });
    const props = (el as { props: { checked?: boolean; indeterminate?: boolean } }).props;
    expect(props.checked).toBe(false);
    expect(props.indeterminate).toBe(true);
    handlerOf(el)?.({ currentTarget: { checked: true } });
    expect(seen).toEqual([true]);
  });
  it("draws the app's checkbox", () => {
    const html = renderToStaticMarkup(<blocks.Checkbox aria-label="Done" checked onCheckedChange={() => undefined} />);
    expect(html).toContain('type="checkbox"');
    expect(html).toContain("cc-checkbox");
  });
});

describe("task 6681: a slot of the RecordPanel never takes the screen down", () => {
  // Round 5: purchase-requests gave `activity` the rows of a history read, and every open of a request showed
  // "The screen did not load". Mutation: return the value from slotOf as it is -> the render below throws.
  const history = [{ history: [{ op: "create", actor: "a@x.test", at: "2026-12-01T09:30:00Z", changes: {} }], next: null }];
  it("draws text, numbers, elements, nothing and lists of these", () => {
    for (const v of ["a", 1, null, undefined, false, <b key="b" />, ["a", <i key="i" />, [2]]]) expect(isDrawable(v)).toBe(true);
    for (const v of [history, { a: 1 }, [{ a: 1 }], new Date()]) expect(isDrawable(v)).toBe(false);
  });
  it("draws nothing for data, and logs one line that names the slot", () => {
    const err = vi.spyOn(console, "error").mockImplementation(() => undefined);
    expect(slotOf("activity", history)).toBeNull();
    expect(err).toHaveBeenCalledTimes(1);
    expect(String(err.mock.calls[0][0])).toContain("`activity` holds data");
    expect(slotOf("activity", <b />)).not.toBeNull();
    err.mockRestore();
  });
  it("the panel sends each slot through slotOf (review of PR 4918: a server render draws no sheet body)", () => {
    // Mutation: put `{activity}` back in the Activity tab -> red.
    const src = readFileSync(path.join(__dirname, "record.tsx"), "utf8");
    expect(src).toContain('{slotOf("children", children)}');
    expect(src).toContain('<TabsContent value="activity">{slotOf("activity", activity)}</TabsContent>');
    expect(src).toContain('{slotOf("footer", footer)}');
  });
});
