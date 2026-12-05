"use client";

/**
 * The integrations of "My access" (ACC-3b).
 *
 * Spec: `project-docs/specs/integrations_console.md` §3.9.5.
 *
 * Each integration of the org, with Yes or No for the member and the reason.
 * Every decision is in `../lib/myIntegrations.ts`. ⚠️ It draws NOTHING for
 * a 404 (`INTEGRATION_ACCESS_ORGS` is off for the org) or a 403. It reads
 * nothing but the member's own answer, so it never names another member.
 */

import { useCallback, useEffect, useState } from "react";

import Button from "@/components/ui/Button";
import { accentForHue } from "@/lib/statusAccent";

import {
  EMPTY_LINE,
  type IntegrationRow,
  type IntegrationsView,
  LOAD_FAILED,
  SHARED_CHAT_LINE,
  fetchMyIntegrations,
  integrationsView,
} from "../lib/myIntegrations";

export function IntegrationsSection() {
  const [view, setView] = useState<IntegrationsView>({ kind: "loading" });

  const load = useCallback(async () => {
    setView({ kind: "loading" });
    setView(integrationsView(await fetchMyIntegrations()));
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  if (view.kind === "hidden") return null;

  return (
    <section aria-labelledby="my-integrations" className="flex flex-col gap-2">
      <h2 id="my-integrations" className="text-xs font-medium text-foreground">
        Integrations
      </h2>
      {view.kind === "loading" ? (
        <p className="text-xs text-muted-foreground" role="status">
          Loading your integrations…
        </p>
      ) : view.kind === "error" ? (
        <div role="alert" className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-destructive">
          <span>{LOAD_FAILED}</span>
          <Button variant="secondary" size="sm" icon="RefreshCw" onClick={() => void load()}>
            Try again
          </Button>
        </div>
      ) : view.kind === "empty" ? (
        <p className="text-xs text-muted-foreground">{EMPTY_LINE}</p>
      ) : (
        <ul className="divide-y divide-border border-y border-border">
          {view.rows.map((row) => (
            <Row key={row.service} row={row} />
          ))}
        </ul>
      )}
      {view.kind === "ready" || view.kind === "empty" ? (
        <p className="text-[11px] text-muted-foreground">{SHARED_CHAT_LINE}</p>
      ) : null}
    </section>
  );
}

function Row({ row }: { row: IntegrationRow }) {
  const accent = accentForHue(row.allowed ? "green" : "gray");
  return (
    <li className="flex items-start gap-2 py-2">
      <div className="min-w-0 flex-1">
        <p className="break-words text-xs text-foreground">{row.name}</p>
        {row.reason ? (
          <p className="text-[11px] text-muted-foreground">{row.reason}</p>
        ) : null}
      </div>
      <span
        className={`shrink-0 rounded-full px-1.5 py-0.5 text-[10px] font-medium ${accent.chip}`}
      >
        {row.allowed ? "Yes" : "No"}
      </span>
    </li>
  );
}
