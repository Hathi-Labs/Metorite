/**
 * A custom screen made from the kit only (L4a, task 4784). It is a fixture, and
 * no page of the app draws it.
 *
 * It imports `react` and `@cc/ui/blocks`, and nothing else, as a screen of a
 * member must (`ai_studio.md` §5.4). It reads through the door that it gets as
 * a prop (L4 pin 5). The tests give it `makeSampleDoor`.
 *
 * Three fences read it. `lib/theme/conformance.test.ts` holds that it passes the
 * design rules. `frameRuntime.test.ts` holds its imports. `e2e/studio-kit-frame.spec.ts`
 * draws it in the frame with `FRAME_CSP`.
 */
import { useEffect, useState } from "react";

import { Button, StudioBlockState, StudioStat, Tabs, type Row, type StudioDataDoor } from "@cc/ui/blocks";

const MEASURES = [
  { id: "count", label: "Visits", icon: "MapPin" },
  { id: "quote", label: "Quotes", icon: "Wallet" },
];

/** The read of the screen: visits by day, with a count and a sum of the quote. */
const SOURCE = {
  action: "object:visit.aggregate",
  args: {
    group_by: { field: "visit_date", bucket: "day" },
    measures: [{ op: "count" }, { op: "sum", field: "amount" }],
  },
};

export default function KitStatScreen({ door }: { door: StudioDataDoor }) {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState("count");
  const [reads, setReads] = useState(0);

  useEffect(() => {
    let live = true;
    door.read(SOURCE).then(
      (r) => { if (live) { setRows(r); setError(null); } },
      (e: unknown) => { if (live) setError(String(e)); },
    );
    return () => { live = false; };
  }, [door, reads]);

  const reload = () => { setRows(null); setError(null); setReads((n) => n + 1); };
  const measure = tab === "quote" ? 1 : 0;
  return (
    <div data-kit-screen="" className="flex flex-col gap-3 p-3">
      <div className="flex items-center justify-between gap-2">
        <Tabs tabs={MEASURES} activeTab={tab} onTabChange={setTab} variant="segmented" chrome="inline" />
        <Button variant="secondary" size="sm" icon="RefreshCw" onClick={reload} loading={rows === null && !error}>
          Reload
        </Button>
      </div>
      {rows && !error ? (
        <StudioStat data={{ label: MEASURES[measure].label, measure, icon: MEASURES[measure].icon }} rows={rows} />
      ) : (
        <StudioBlockState
          shape="tile"
          noun="visits"
          loading={rows === null && !error}
          error={error}
          forbidden={false}
          rows={rows?.length ?? 0}
          filtersActive={false}
          onRetry={reload}
        />
      )}
    </div>
  );
}
