import { useEffect, useState } from "react";

import { Button, EmptyState, PageHeader } from "@cc/ui/blocks";
import type { Row, StudioDataDoor } from "@cc/ui/blocks";

export default function Screen({ door }: { door: StudioDataDoor }) {
  const [rows, setRows] = useState<Row[] | null>(null);
  const load = () => door.read({ action: "object:quote.list", args: { limit: 100 } }).then(setRows, () => setRows([]));
  useEffect(() => {
    void load();
  }, [door]);
  const add = async () => {
    const res = await door.run("object:quote.create", {
      data: { number: "Q-0001", customer: "Spike", lines: [{ data: { item: "One", quantity: 2 } }] },
    });
    if (res.ok) await load();
  };
  return (
    <div className="flex flex-col gap-4 p-4">
      <PageHeader title="Quotes" description={`${rows?.length ?? 0} quotes`} />
      {rows && rows.length === 0 ? (
        <EmptyState icon="FileText" title="No quotes yet" description="Add the first quote." action={<Button variant="primary" onClick={() => void add()}>New quote</Button>} />
      ) : (
        <ul>{(rows ?? []).map((r) => <li key={String(r.id)}>{String(r.number)} {String(r.customer)}</li>)}</ul>
      )}
    </div>
  );
}
