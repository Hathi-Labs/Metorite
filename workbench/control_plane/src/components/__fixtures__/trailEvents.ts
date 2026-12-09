/**
 * The tool steps of a Studio build turn, for the trail tests and the visual rig (STU-CHAT, task 5842).
 *
 * Each event has the shape that the chat stream gives (`chatStream.ts`): the arguments come whole,
 * and the result is the JSON text of the tool. The times are fixed, so a render is the same text
 * each time. `NOW` is the clock that a test sets before it renders a running step.
 */
import type { ToolEvent } from "@/components/MarkdownMessage";

/** The clock of a test: 2026-12-09 12:00:00 UTC. */
export const NOW = Date.UTC(2026, 11, 9, 12, 0, 0);
const T0 = NOW - 60_000;

const CHART_FILE = [
  'import { LineChart, Line, XAxis, YAxis } from "recharts";',
  'import { format } from "date-fns";',
  'import { Card } from "@cc/ui/blocks";',
  "",
  "export default function Sales({ rows }: { rows: { day: string; total: number }[] }) {",
  "  return (",
  "    <Card title=\"Sales\">",
  "      <LineChart width={480} height={240} data={rows}>",
  "        <XAxis dataKey=\"day\" tickFormatter={(d) => format(new Date(d), \"d MMM\")} />",
  "        <YAxis />",
  "        <Line dataKey=\"total\" />",
  "      </LineChart>",
  "    </Card>",
  "  );",
  "}",
].join("\n");

/** A save of a new file that imports two curated libraries. */
export const SAVE_NEW: ToolEvent = {
  id: "save-new",
  name: "studio_file_save",
  args: {
    package_id: "pkg_1",
    based_on: "empty",
    changes: [{ op: "write", path: "screens/sales/index.tsx", text: `${CHART_FILE}\n` }],
  },
  result: JSON.stringify({
    ok: true, errors: [], package_id: "pkg_1", based_on: "a".repeat(64),
    changed: [{ path: "screens/sales/index.tsx", op: "write", lines_before: null, lines_after: 15 }],
    diff: "<<<STUDIO FILE DIFF 0123456789abcdef>>>\n--- a/screens/sales/index.tsx\n+++ b/screens/sales/index.tsx\n<<<END STUDIO FILE DIFF 0123456789abcdef>>>",
    diff_lines: 2, note: "Saved.",
  }),
  status: "done",
  startedAt: T0,
  endedAt: T0 + 1_400,
  segmentCutoff: 1,
};

/** A patch of an existing file: one line out, two lines in. */
export const SAVE_PATCH: ToolEvent = {
  id: "save-patch",
  name: "studio_file_save",
  args: {
    package_id: "pkg_1",
    based_on: "a".repeat(64),
    changes: [{
      op: "patch",
      path: "screens/sales/index.tsx",
      find: '        <Line dataKey="total" />',
      replace: '        <Line dataKey="total" stroke="currentColor" />\n        <Line dataKey="target" strokeDasharray="4 4" />',
    }],
  },
  result: JSON.stringify({
    ok: true, errors: [], package_id: "pkg_1", based_on: "b".repeat(64),
    changed: [{ path: "screens/sales/index.tsx", op: "patch", lines_before: 15, lines_after: 16 }],
    note: "Saved.",
  }),
  status: "done",
  startedAt: T0 + 9_000,
  endedAt: T0 + 9_800,
  segmentCutoff: 2,
};

/** A check of the screens that found two problems. */
export const CHECK_ERRORS: ToolEvent = {
  id: "check-errors",
  name: "studio_check_screen",
  args: { package_id: "pkg_1" },
  result: JSON.stringify({
    ok: false, errors: [], package_id: "pkg_1", check: "errors",
    screens: ["screens/sales/index.tsx"], failed: ["screens/sales/index.tsx"],
    lines: "<<<STUDIO CHECK 0123456789abcdef>>>\nscreens/sales/index.tsx:9:41 Cannot find name 'formatDay'.\nscreens/sales/index.tsx:12:9 Property 'stroke' is missing.\n<<<END STUDIO CHECK 0123456789abcdef>>>",
    rounds_left: 2, note: "The screens have errors.",
  }),
  status: "done",
  startedAt: T0 + 2_000,
  endedAt: T0 + 3_100,
  segmentCutoff: 1,
};

/** A check of the screens with no problem. */
export const CHECK_OK: ToolEvent = {
  id: "check-ok",
  name: "studio_check_screen",
  args: { package_id: "pkg_1" },
  result: JSON.stringify({ ok: true, errors: [], package_id: "pkg_1", check: "ok", screens: ["screens/sales/index.tsx"], note: "Each screen compiles." }),
  status: "done",
  startedAt: T0 + 10_000,
  endedAt: T0 + 10_900,
  segmentCutoff: 2,
};

/** A shell command in the sandbox that installs a package, then runs a script. */
export const RUN_INSTALL: ToolEvent = {
  id: "run-install",
  name: "run_command",
  args: { command: "pip install openpyxl==3.1.5 && python3 /workspace/.run/import_sales.py" },
  result: [
    "run_command — exit 0 in 6.2 s",
    "Collecting openpyxl==3.1.5",
    "  Downloading openpyxl-3.1.5-py2.py3-none-any.whl (250 kB)",
    "Collecting et-xmlfile",
    "  Downloading et_xmlfile-2.0.0-py3-none-any.whl (18 kB)",
    "Installing collected packages: et-xmlfile, openpyxl",
    "Successfully installed et-xmlfile-2.0.0 openpyxl-3.1.5",
    ...Array.from({ length: 24 }, (_, i) => `row ${i + 1}: imported`),
    "Imported 24 rows from sales.xlsx",
  ].join("\n"),
  status: "done",
  startedAt: T0 + 4_000,
  endedAt: T0 + 10_200,
  segmentCutoff: 1,
};

/** A Python script of the chat that failed with an error. */
export const PY_FAILED: ToolEvent = {
  id: "py-failed",
  name: "compute_run",
  args: { code: "import pandas as pd\nrows = pd.read_csv('sales.csv')\nprint(rows.total.sum())" },
  result: JSON.stringify({
    ok: false, exit_code: 1, timed_out: false, truncated: false, files: [],
    stdout: "",
    stderr: "Traceback (most recent call last):\n  File \"<run>\", line 2, in <module>\nFileNotFoundError: sales.csv",
  }),
  status: "done",
  startedAt: T0 + 11_000,
  endedAt: T0 + 12_300,
  segmentCutoff: 2,
};

/** A save that the member stopped on its card. */
export const SAVE_STOPPED: ToolEvent = {
  id: "save-stopped",
  name: "studio_file_save",
  args: { package_id: "pkg_1", based_on: "b".repeat(64), changes: [{ op: "write", path: "screens/sales/notes.ts", text: "export const x = 1;\n" }] },
  result: JSON.stringify({ ok: false, errors: ["Nothing was saved. The decision was declined."], decision: "declined", note: "The member said no." }),
  status: "done",
  startedAt: T0 + 13_000,
  endedAt: T0 + 15_000,
  segmentCutoff: 3,
};

/** A read of the files of the app. */
export const READ_FILES: ToolEvent = {
  id: "read-files",
  name: "studio_files",
  args: { package_id: "pkg_1" },
  result: JSON.stringify({ ok: true, count: 3, files: ["screens/sales/index.tsx", "screens/home/index.tsx", "lib/format.ts"] }),
  status: "done",
  startedAt: T0 + 500,
  endedAt: T0 + 700,
  segmentCutoff: 1,
};

/** A check that runs now. */
export const CHECK_RUNNING: ToolEvent = {
  id: "check-running",
  name: "studio_check_screen",
  args: { package_id: "pkg_1" },
  status: "running",
  startedAt: NOW - 4_000,
  segmentCutoff: 2,
};

/** The steps of a finished build turn, in the order they ran. */
export const FINISHED_TURN: ToolEvent[] = [READ_FILES, SAVE_NEW, CHECK_ERRORS, RUN_INSTALL, SAVE_PATCH, CHECK_OK, PY_FAILED, SAVE_STOPPED];

/** The steps of a build turn that still runs: the last one is a check. */
export const RUNNING_TURN: ToolEvent[] = [READ_FILES, SAVE_NEW, CHECK_ERRORS, RUN_INSTALL, CHECK_RUNNING];

/** The text of the model between the steps of {@link FINISHED_TURN}, then the answer. */
export const TURN_SEGMENTS = [
  { id: "s0", text: "I will read the app first, then add a sales chart." },
  { id: "s1", text: "The check found two problems. I will fix the line colour and add a target line." },
  { id: "s2", text: "I could not read the CSV, so I kept the chart on the sample rows." },
  { id: "s3", text: "The sales screen now shows a line chart of the daily total, with a dashed target line." },
];

/** The text of the model in {@link RUNNING_TURN}: two segments, and no answer yet. */
export const RUNNING_SEGMENTS = TURN_SEGMENTS.slice(0, 2);

const LONG_FILE = ['import { LineChart, Line } from "recharts";', ...Array.from({ length: 59 }, (_, i) => `export const row${i + 1} = { label: "Row ${i + 1}", total: ${i + 1} * 100 };`)].join("\n");

/**
 * A save of a long new file, with the result cut by the stream at 2,000 characters
 * (`event_translator.RESULT_CAP`): the `changed` rows are whole, the `diff` is cut, and the text is
 * no JSON.
 */
export const SAVE_CUT: ToolEvent = {
  id: "save-cut",
  name: "studio_file_save",
  args: { package_id: "pkg_1", based_on: "b".repeat(64), changes: [{ op: "write", path: "screens/rows/index.tsx", text: `${LONG_FILE}\n` }] },
  result: JSON.stringify({
    ok: true, errors: [], package_id: "pkg_1", based_on: "c".repeat(64),
    changed: [{ path: "screens/rows/index.tsx", op: "write", lines_before: null, lines_after: 60 }],
    diff: `<<<STUDIO FILE DIFF 0123456789abcdef>>>\n--- a/screens/rows/index.tsx\n+++ b/screens/rows/index.tsx\n@@ -0,0 +1,60 @@\n${LONG_FILE.split("\n").map((l) => `+${l}`).join("\n")}`,
    diff_lines: 64, note: "Saved.",
  }).slice(0, 2000),
  status: "done",
  startedAt: T0 + 16_000,
  endedAt: T0 + 16_900,
  segmentCutoff: 3,
};

/** A result card that a tool of the turn showed, after the first two segments. */
export const RESULT_CARD = {
  name: "generative_ui",
  value: { type: "card", props: { title: "Sales chart ready" }, children: [] },
  segmentCutoff: 2,
};

/** The line of the approval that the member gave to the first save, at its time. */
export const SAVE_APPROVED = {
  key: "rcpt-save-new",
  label: "Save 1 file change in the draft?",
  kind: "approved" as const,
  intent: "approved" as const,
  cutoff: 1,
  at: (SAVE_NEW.startedAt ?? 0) + 900,
};
