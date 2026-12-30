// What each vendor billed us. The read runs on the page with the caller's own
// token: a money figure of the whole business belongs on no browser request.

import type { ProviderSpend } from "@/lib/contract";
import { vendorLabel } from "@/lib/providerGuides";
import { formatUsd, vendorRows, vendorTotal } from "@/lib/vendorSpend";
import { Toned } from "../ui/Status";
import { Cell, Name, Row, Table } from "../ui/Table";

const COLS = [
  { label: "Vendor" },
  { label: "Calls", num: true, tip: "Calls on a customer's own key are not counted" },
  { label: "Cost", num: true },
  { label: "Vendor stated", num: true, tip: "The part that an invoice agrees with" },
  { label: "Our estimate", num: true, tip: "Worked out from the prices that we saved" },
];

export default function ByVendor({
  spend,
  allDates = false,
}: {
  spend: ProviderSpend[];
  /** The figures above count from a start date, and this table does not. */
  allDates?: boolean;
}) {
  const rows = vendorRows(spend);
  const total = vendorTotal(rows);
  return (
    <Table
      label="Money by vendor"
      cols={COLS}
      empty={rows.length === 0 ? "No calls" : null}
      foot={
        rows.length > 0 && (
          <>
            {total ? (
              <span>
                Total {formatUsd(total.cost)}, {total.ours > 0 ? `${formatUsd(total.stated)} stated` : "all stated"}
              </span>
            ) : (
              <span>No cost recorded</span>
            )}
            {allDates && <span>Older records are in this table</span>}
            {total !== null && total.unknown > 0 && <Toned tone="warn">{total.unknown} not known</Toned>}
          </>
        )
      }
    >
      {rows.map((r) => (
        <Row key={r.provider}>
          <Cell>
            <Name>{vendorLabel(r.provider)}</Name>
          </Cell>
          <Cell num>{r.calls.toLocaleString("en-IN")}</Cell>
          {r.cost === null ? (
            // 🔴 Not "free". A call with no price and a free call both arrive as 0.
            <Cell num tone="warn" tip="Free, or a model has no price">
              Not known
            </Cell>
          ) : (
            <Cell num>{formatUsd(r.cost)}</Cell>
          )}
          {/* "None" and not $0.00: this vendor states no cost. */}
          <Cell num muted={r.stated === null}>
            {r.stated === null ? "None" : formatUsd(r.stated)}
          </Cell>
          <Cell num muted={!r.ours}>{r.ours ? formatUsd(r.ours) : "—"}</Cell>
        </Row>
      ))}
    </Table>
  );
}
