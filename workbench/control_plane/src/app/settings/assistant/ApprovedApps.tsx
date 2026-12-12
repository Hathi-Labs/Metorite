"use client";

/**
 * Settings → Assistant settings → "Apps you approved" (task 6229, item 38).
 *
 * One row for each operation that the member approved with a card in the chat.
 * The chat asks no new card for it for 30 days. Withdraw ends that at once, and
 * the next call asks a card again. The list is the member's own, for all orgs.
 *
 * `ApprovedAppsView` is a pure view (props to markup). `ApprovedAppsSection` is
 * the container: it loads, and it holds the busy and error state of each row.
 * A failed load is an error with Retry, never the empty line.
 */

import { useCallback, useEffect, useState } from "react";

import Button from "@/components/ui/Button";
import { SkeletonRows } from "@/components/ui/Skeleton";

import {
  APPROVED_EMPTY,
  APPROVED_LOAD_ERROR,
  APPROVED_WITHDRAW_ERROR,
  approvalDate,
  fetchApprovedApps,
  withdrawApprovedApp,
  type ApprovedApp,
} from "./lib/approvedApps";

export interface ApprovedAppsViewProps {
  status: "loading" | "error" | "ready";
  rows: ApprovedApp[];
  busy: Record<string, boolean>;
  errors: Record<string, string>;
  onWithdraw: (id: string) => void;
  onRetry: () => void;
}

export function ApprovedAppsView(v: ApprovedAppsViewProps) {
  return (
    <section id="approved-apps" className="scroll-mt-4 space-y-3" aria-labelledby="approved-apps-title">
      <div>
        <h3 id="approved-apps-title" className="text-sm font-semibold text-foreground">
          Apps you approved
        </h3>
        <p className="mt-0.5 text-xs text-muted-foreground">
          The assistant asks no new card for these for 30 days. Withdraw one, and it asks again.
        </p>
      </div>
      {v.status === "loading" ? <SkeletonRows count={2} /> : null}
      {v.status === "error" ? (
        <div role="alert" className="space-y-2 rounded-lg border border-border bg-card p-3">
          <p className="text-sm text-foreground">{APPROVED_LOAD_ERROR}</p>
          <Button size="sm" variant="secondary" icon="RefreshCw" onClick={v.onRetry}>
            Retry
          </Button>
        </div>
      ) : null}
      {v.status === "ready" && v.rows.length === 0 ? (
        <p className="text-xs text-muted-foreground" data-testid="approved-apps-empty">
          {APPROVED_EMPTY}
        </p>
      ) : null}
      {v.status === "ready" && v.rows.length > 0 ? (
        <ul className="space-y-2">
          {v.rows.map((r) => (
            <li key={r.id} className="space-y-1 rounded-lg border border-border bg-card px-3 py-2">
              <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                <div className="min-w-0 flex-1 space-y-0.5">
                  <p className="break-words text-sm font-medium text-foreground">{r.server}</p>
                  <p className="break-words text-sm text-foreground">{r.label}</p>
                  <p className="text-xs text-muted-foreground">
                    Approved {approvalDate(r.approved_at)}. Until {approvalDate(r.expires_at)}.
                  </p>
                </div>
                <div className="sm:shrink-0">
                  <Button
                    size="sm"
                    variant="secondary"
                    aria-label={`Withdraw the approval of ${r.label} on ${r.server}`}
                    loading={v.busy[r.id]}
                    disabled={v.busy[r.id]}
                    onClick={() => v.onWithdraw(r.id)}
                  >
                    Withdraw
                  </Button>
                </div>
              </div>
              {v.errors[r.id] ? (
                <p role="alert" className="text-xs text-destructive">
                  {v.errors[r.id]}
                </p>
              ) : null}
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}

export default function ApprovedAppsSection() {
  const [status, setStatus] = useState<ApprovedAppsViewProps["status"]>("loading");
  const [rows, setRows] = useState<ApprovedApp[]>([]);
  const [busy, setBusy] = useState<Record<string, boolean>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});

  const load = useCallback(() => {
    setStatus("loading");
    fetchApprovedApps().then(
      (list) => {
        setRows(list);
        setStatus("ready");
      },
      () => setStatus("error"),
    );
  }, []);
  useEffect(load, [load]);

  const onWithdraw = useCallback((id: string) => {
    setBusy((b) => ({ ...b, [id]: true }));
    setErrors((e) => ({ ...e, [id]: "" }));
    withdrawApprovedApp(id).then(
      () => {
        setRows((list) => list.filter((r) => r.id !== id));
        setBusy((b) => ({ ...b, [id]: false }));
      },
      () => {
        setErrors((e) => ({ ...e, [id]: APPROVED_WITHDRAW_ERROR }));
        setBusy((b) => ({ ...b, [id]: false }));
      },
    );
  }, []);

  return (
    <ApprovedAppsView
      status={status}
      rows={rows}
      busy={busy}
      errors={errors}
      onWithdraw={onWithdraw}
      onRetry={load}
    />
  );
}
