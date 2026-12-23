// ORG-USAGE-1 fix round 2: the load error of the Usage tab, the sort label of a
// phone, and the counts of the chip and the muted group.
//
// ORG-USAGE-2d fix round 1. Mutation (R7), run on 2026-12-22, then restored:
// (b) `today` fixed at mount, `const [today] = useState(() => indiaToday());`.
//     Red: 2 of 181, the two tests of "today of the tab past midnight".
import { isValidElement, type ReactElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { readFileSync } from "node:fs";
import { describe, expect, it, vi } from "vitest";

import FilterPills from "@/components/FilterPills";

import Button from "@/components/ui/Button";
import Input from "@/components/ui/Input";

import UsageTab, { UsageLoadError, UsageRangeBar, othersLabel } from "./UsageTab";
import type { UsageReport } from "./lib/usageTable";

/** Each React element under *node*, depth first. */
function elements(node: ReactNode): ReactElement[] {
  if (!isValidElement(node)) return [];
  const el = node as ReactElement<{ children?: ReactNode }>;
  const kids = ([] as ReactNode[]).concat(el.props.children ?? []);
  return [el, ...kids.flatMap(elements)];
}

describe("a failed first read keeps the tab (fix round 2)", () => {
  const message = "Could not load the usage counts. The server may be busy or restarting. Try again.";

  it("says what happened and offers Try again", () => {
    const html = renderToStaticMarkup(<UsageLoadError message={message} onRetry={() => {}} />);
    expect(html).toContain("busy or restarting");
    expect(html).toContain("Try again");
    expect(html).toContain('role="alert"');
  });

  it("Try again reads the report again", () => {
    const retry = vi.fn();
    const tree = UsageLoadError({ message, onRetry: retry });
    const button = elements(tree).find(
      (el) => (el.props as { children?: ReactNode }).children === "Try again",
    );
    expect(button).toBeDefined();
    (button!.props as { onClick: () => void }).onClick();
    expect(retry).toHaveBeenCalledTimes(1);
  });
});

describe("the sort pills of a phone", () => {
  it("tell a screen reader that they sort", () => {
    const html = renderToStaticMarkup(
      <FilterPills label="Sort by" items={[{ id: "name", label: "Name" }]} activeId="name" onChange={() => {}} />,
    );
    expect(html).toContain('aria-label="Sort by"');
    expect(html).not.toContain('aria-label="Filters"');
  });

  it("the Usage tab names its sort pills Sort by", () => {
    const tab = readFileSync(`${__dirname}/UsageTab.tsx`, "utf8");
    // Mutation: the strip back to "Filters" -> red.
    expect(tab).toMatch(/<FilterPills\s+label="Sort by"/);
  });

  it("keep the old name for a filter strip", () => {
    const html = renderToStaticMarkup(
      <FilterPills items={[{ id: "all", label: "All" }]} activeId="all" onChange={() => {}} />,
    );
    expect(html).toContain('aria-label="Filters"');
  });
});

describe("the chip and the muted group count apart", () => {
  it("the muted group names its own count", () => {
    expect(othersLabel(2)).toBe("Invited or suspended · 2. Not counted in the line above.");
  });
});

describe("the range bar (ORG-USAGE-2d)", () => {
  const base = {
    start: "2026-12-16",
    end: "2026-12-22",
    today: "2026-12-22",
    reason: "",
    canReset: false,
    canDownload: true,
    downloading: false,
    onEdit: () => {},
    onReset: () => {},
    onDownload: () => {},
  };
  const buttons = (tree: ReactNode) => elements(tree).filter((el) => el.type === Button);
  const label = (el: ReactElement) => (el.props as { children?: ReactNode }).children;

  it("uses the shared date field, with today in India as its max", () => {
    const inputs = elements(UsageRangeBar(base)).filter((el) => el.type === Input);
    expect(inputs).toHaveLength(2);
    for (const el of inputs) {
      const p = el.props as { type: string; max: string; min: string };
      expect(p.type).toBe("date");
      expect(p.max).toBe("2026-12-22");
      expect(p.min).toBe("2000-01-01");
    }
  });

  it("an edit of each field reaches the tab", () => {
    const onEdit = vi.fn();
    const inputs = elements(UsageRangeBar({ ...base, onEdit })).filter((el) => el.type === Input);
    (inputs[0].props as { onChange: (e: unknown) => void }).onChange({ target: { value: "2026-11-01" } });
    (inputs[1].props as { onChange: (e: unknown) => void }).onChange({ target: { value: "2026-11-30" } });
    expect(onEdit.mock.calls).toEqual([
      ["start", "2026-11-01"],
      ["end", "2026-11-30"],
    ]);
  });

  it("Download is disabled while the range is invalid, and the reason shows", () => {
    const reason = "Choose a start day and an end day.";
    const tree = UsageRangeBar({ ...base, end: "", reason, canDownload: false });
    const download = buttons(tree).find((el) => label(el) === "Download CSV");
    expect((download!.props as { disabled: boolean }).disabled).toBe(true);
    const html = renderToStaticMarkup(tree);
    expect(html).toContain(reason);
    expect(html).toContain('role="alert"');
    expect(html).toContain('aria-invalid="true"');
  });

  it("Download calls the handler of the tab", () => {
    const onDownload = vi.fn();
    const download = buttons(UsageRangeBar({ ...base, onDownload })).find(
      (el) => label(el) === "Download CSV",
    );
    expect((download!.props as { disabled: boolean }).disabled).toBe(false);
    (download!.props as { onClick: () => void }).onClick();
    expect(onDownload).toHaveBeenCalledTimes(1);
  });

  it("the reset shows only away from the default, and goes back to it", () => {
    expect(buttons(UsageRangeBar(base)).some((el) => label(el) === "Last 7 days")).toBe(false);
    const onReset = vi.fn();
    const reset = buttons(UsageRangeBar({ ...base, canReset: true, onReset })).find(
      (el) => label(el) === "Last 7 days",
    );
    (reset!.props as { onClick: () => void }).onClick();
    expect(onReset).toHaveBeenCalledTimes(1);
  });

  it("the tab sends a range only from a passed check, and resets to the default", () => {
    const tab = readFileSync(`${__dirname}/UsageTab.tsx`, "utf8");
    // Fix round 2: the range waits for the quiet time in the sender.
    expect(tab).toContain("sender.edit(edit.draft, at, onRange);");
    // Download shows a reason that waits, and sends a read that waits.
    expect(tab).toMatch(/const onDownload = async \(\) => \{[\s\S]{0,160}sender\.flush\(\);\s*if \(!current\) return;/);
    expect(tab).toContain("onCommit={sender.flush}");
    expect(tab).toContain("canDownload={current !== null}");
    expect(tab).toMatch(/const onReset = \(\) => \{[\s\S]{0,220}onRange\(null\);/);
    expect(tab).toContain("const answer = await downloadUsageCsv(current);");
    // Fix round 2: an answer of a range that the inputs left is dropped.
    expect(tab).toMatch(/const asked = sender\.version\(\);[\s\S]{0,160}if \(asked === sender\.version\(\)\) setDownload\(answer\);/);
    // "Last 7 days" drops the read that waits, and applies at once.
    expect(tab).toMatch(/sender\.cancel\(\);\s*onRange\(null\);/);
    // The page wires the range of the hook to the tab.
    const page = readFileSync(`${__dirname}/OrganizationAdmin.tsx`, "utf8");
    expect(page).toContain("onRange={usage.setRange}");
  });
});

describe("the range bar after a fault (ORG-USAGE-2d fix round 1)", () => {
  const base = {
    start: "2026-11-01",
    end: "2026-11-30",
    today: "2026-12-22",
    reason: "",
    canReset: true,
    canDownload: true,
    downloading: false,
    onEdit: () => {},
    onReset: () => {},
    onDownload: () => {},
  };

  it("a download fault shows in the place of the reason, and the inputs stay valid", () => {
    const fault = "Could not download the file. The connection failed. Try again.";
    const html = renderToStaticMarkup(UsageRangeBar({ ...base, fault }));
    expect(html).toContain(fault);
    expect(html).toContain('id="usage-range-fault"');
    expect(html).toContain('aria-describedby="usage-range-fault"');
    expect(html).toContain('role="alert"');
    expect(html).toContain('class="text-xs text-destructive"');
    expect(html).not.toContain("aria-invalid");
  });

  it("a range reason still marks both inputs as invalid", () => {
    const reason = "The server refused this range. Choose two other days.";
    const html = renderToStaticMarkup(UsageRangeBar({ ...base, reason }));
    expect(html).toContain(reason);
    expect(html.match(/aria-invalid="true"/g)).toHaveLength(2);
  });

  // Fix round 2: a 422 reason no longer hides a newer download fault.
  it("a reason and a download fault both show, the reason first", () => {
    const reason = "The server refused this range. Choose two other days.";
    const fault = "Could not download the file. The connection failed. Try again.";
    const html = renderToStaticMarkup(UsageRangeBar({ ...base, reason, fault }));
    expect(html.indexOf(reason)).toBeGreaterThan(-1);
    expect(html.indexOf(fault)).toBeGreaterThan(html.indexOf(reason));
    expect(html).toContain('aria-describedby="usage-range-reason usage-range-fault"');
  });

  it("each input sends a blur to the tab, so a range that waits reads at once", () => {
    const onCommit = vi.fn();
    const inputs = elements(UsageRangeBar({ ...base, onCommit })).filter((el) => el.type === Input);
    for (const el of inputs) (el.props as { onBlur: () => void }).onBlur();
    expect(onCommit).toHaveBeenCalledTimes(2);
  });

  it("the tab sends a 422 of the download to the reason, and any other fault apart", () => {
    const tab = readFileSync(`${__dirname}/UsageTab.tsx`, "utf8");
    // Fix round 3: the client reason is the one that the sender let show.
    expect(tab).toContain('reason={shownReason || (download.range ? download.message : "") || rangeError}');
    expect(tab).toContain("createRangeSender(setShownReason, schedule)");
    expect(tab).not.toMatch(/reason=\{checked/);
    expect(tab).toContain('fault={download.range ? "" : download.message}');
  });
});

describe("today of the tab past midnight (ORG-USAGE-2d fix round 1)", () => {
  const shown: UsageReport = {
    window: { start: "2029-12-25", end: "2029-12-31", days: 7, tz: "Asia/Kolkata" },
    rows: [],
    company: { members: 0, used: 0, questions: 0, credits: "0.0000" },
    rest: { credits: "0.0000" },
    ai: { available: true },
  };
  const props = {
    report: shown,
    loading: false,
    error: "",
    onRefresh: () => {},
    range: null,
    rangeError: "",
    onRange: () => {},
  };

  it("the inputs' max is the day of the injected clock (mutation b)", () => {
    // 18:31 UTC on 31 Dec 2029 is 00:01 on 1 Jan 2030 in India.
    const html = renderToStaticMarkup(
      <UsageTab {...props} now={() => new Date("2029-12-31T18:31:00Z")} />,
    );
    expect(html.match(/max="2030-01-01"/g)).toHaveLength(2);
  });

  it("the tab reads today at each use, and never keeps it in state (mutation b)", () => {
    const tab = readFileSync(`${__dirname}/UsageTab.tsx`, "utf8");
    expect(tab).not.toMatch(/useState\([^)]*(indiaToday|rangeToday)/);
    expect(tab).toContain("const today = rangeToday(now(), report, chosen);");
    // The edit check reads the clock at the edit, not at the last render.
    expect(tab).toMatch(/const onEdit = [\s\S]{0,80}const at = rangeToday\(now\(\), report, chosen\);\s*const edit = editRange\(inputs, field, value, at\);/);
  });
});
