"use client";

/**
 * /studio/mcp-tools — the approval of the MCP tools of the org (WS-STU B1b-4,
 * `ai_studio_rows/B1b-4.md`).
 *
 * A member reads the tools of each connected MCP server. A member with
 * `integrations:manage` approves the text of one tool at a time. The page
 * sits under the same `/studio` gate as the library: the nav pane `feature`
 * and the `STUDIO_ORGS` switch of the gateway. It is a sub-page of Studio,
 * with no nav entry of its own.
 *
 * A list and a detail, as on `/studio/approvals`. A row picks a tool. The
 * detail (`ToolDetail.tsx`) shows the whole text, and Approve sits below it.
 * No row of the list holds Approve, because a row shows only the start.
 *
 * ⚠️ The description of a tool is untrusted text from another party. It never
 * goes through HTML or markdown. Approve sends the hash that the member READ,
 * and never a hash that the browser made.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { useAccess } from "@/components/AccessProvider";
import { AppTopBar } from "@/components/AppTopBar";
import { EmptyState } from "@/components/EmptyState";
import { PageHeader } from "@/components/PageHeader";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { hasCapability } from "@/lib/access";
import { scrollsToDetail } from "@/lib/studio/approvalsModel";
import { approveTool, listMcpTools, refreshServer } from "@/lib/studio/mcpToolsApi";
import {
  NO_MANAGE,
  NO_SERVERS,
  STALE_NOTE,
  afterReread,
  approveOutcome,
  canApprove,
  clip,
  confirmCopy,
  groupByServer,
  stateWords,
  type McpTool,
} from "@/lib/studio/mcpToolsModel";

import { ToolDetail } from "./ToolDetail";

/** The `lg` breakpoint, where the detail sits beside the list. */
const WIDE = "(min-width: 64rem)";

type Load =
  | { kind: "loading" }
  | { kind: "refused"; detail: string }
  | { kind: "error"; detail: string }
  | { kind: "ready"; tools: McpTool[]; stale: boolean };

export default function McpToolsPage() {
  const { access } = useAccess();
  const manage = hasCapability(access, "integrations:manage");
  const [load, setLoad] = useState<Load>({ kind: "loading" });
  const [asking, setAsking] = useState<McpTool | null>(null);
  const [busy, setBusy] = useState(false);
  const [refreshing, setRefreshing] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [refusal, setRefusal] = useState<string | null>(null);
  const [offerRefresh, setOfferRefresh] = useState<string | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  // Below lg the detail sits under the list. A pick brings it into view once.
  const detailRef = useRef<HTMLDivElement | null>(null);
  const scrolledTo = useRef<string | null>(null);
  useEffect(() => {
    const wide = typeof window !== "undefined" && window.matchMedia(WIDE).matches;
    if (!scrollsToDetail(picked, scrolledTo.current, wide)) return;
    scrolledTo.current = picked;
    detailRef.current?.scrollIntoView({ block: "start" });
  }, [picked]);

  // True when the list was read again.
  const read = useCallback(async (): Promise<boolean> => {
    const r = await listMcpTools();
    if (r.ok) setLoad({ kind: "ready", tools: r.data.tools, stale: r.data.stale });
    else if (r.status === 403 || r.status === 404) setLoad({ kind: "refused", detail: r.detail });
    else setLoad({ kind: "error", detail: r.detail });
    return r.ok;
  }, []);

  useEffect(() => {
    let live = true;
    void listMcpTools().then((r) => {
      if (!live) return;
      if (r.ok) setLoad({ kind: "ready", tools: r.data.tools, stale: r.data.stale });
      else if (r.status === 403 || r.status === 404) setLoad({ kind: "refused", detail: r.detail });
      else setLoad({ kind: "error", detail: r.detail });
    });
    return () => { live = false; };
  }, []);

  async function refresh(server: string) {
    setRefreshing(server);
    setNotice(null);
    setRefusal(null);
    setOfferRefresh(null);
    const r = await refreshServer(server);
    setRefreshing(null);
    if (r.ok) setNotice(`${clip(server, 60)}: ${r.data.tools} tools read.`);
    else setRefusal(r.detail);
    await read();
  }

  async function confirm() {
    if (!asking) return;
    const tool = asking;
    setBusy(true);
    // The hash that the row showed. The page never makes a hash.
    const r = await approveTool(tool.server, tool.tool, tool.textHash);
    setBusy(false);
    setAsking(null);
    setNotice(null);
    setRefusal(null);
    setOfferRefresh(null);
    if (r.ok) {
      setNotice(`${clip(tool.tool, 64)} is approved.`);
      await read();
      return;
    }
    const out = approveOutcome(r.status, r.code, r.detail);
    setRefusal(out.message);
    if (out.kind === "refresh") setOfferRefresh(tool.server);
    // The sentence says what really happened to the read again.
    if (out.kind === "reread") setRefusal(afterReread(await read()));
  }

  const copy = asking ? confirmCopy(asking) : null;
  const groups = load.kind === "ready" ? groupByServer(load.tools) : [];
  // The detail follows the list: a read again shows the new text and its new hash.
  const row = load.kind === "ready" ? (load.tools.find((t) => t.id === picked) ?? null) : null;

  return (
    <div className="flex h-full flex-col">
      <AppTopBar title="MCP tools" subtitle="Studio" back={{ href: "/studio", label: "Back to Studio" }} />
      <div className="flex-1 overflow-y-auto">
        {notice ? <p role="status" className="px-3 pt-3 text-xs text-foreground sm:px-4">{notice}</p> : null}
        {refusal ? (
          <div className="flex flex-wrap items-center gap-2 px-3 pt-3 sm:px-4">
            <p role="alert" className="text-xs text-destructive">{refusal}</p>
            {offerRefresh ? (
              <Button variant="secondary" size="sm" icon="RefreshCw" disabled={refreshing !== null} onClick={() => void refresh(offerRefresh)}>
                Refresh {clip(offerRefresh, 60)}
              </Button>
            ) : null}
          </div>
        ) : null}
        {load.kind === "loading" ? <SkeletonRows count={4} /> : null}
        {load.kind === "refused" ? <p role="alert" className="p-3 text-sm text-foreground sm:p-4">{load.detail}</p> : null}
        {load.kind === "error" ? (
          <div className="flex flex-col items-center gap-2 p-6 text-center">
            <p role="alert" className="text-sm text-destructive">{load.detail}</p>
            <Button variant="secondary" size="sm" onClick={() => { setLoad({ kind: "loading" }); void read(); }}>Try again</Button>
          </div>
        ) : null}
        {load.kind === "ready" && load.stale ? <p className="px-3 pt-3 text-xs text-muted-foreground sm:px-4">{STALE_NOTE}</p> : null}
        {load.kind === "ready" && !manage ? <p className="px-3 pt-3 text-xs text-muted-foreground sm:px-4">{NO_MANAGE}</p> : null}
        {load.kind === "ready" && groups.length === 0 ? (
          <EmptyState icon="Plug" message="No MCP tools to show." hint={NO_SERVERS} />
        ) : null}
        {groups.length > 0 ? (
          <div className="grid grid-cols-1 lg:grid-cols-3">
            <div className="flex flex-col border-b border-border lg:border-b-0 lg:border-r">
              {groups.map((g) => (
                <section key={g.server} aria-label={`Server ${clip(g.server, 60)}`} className="flex flex-col gap-2 p-3 sm:p-4">
                  <PageHeader
                    wrapTitle
                    title={clip(g.server, 60)}
                    subtitle={`${g.tools.length} ${g.tools.length === 1 ? "tool" : "tools"}`}
                    actions={
                      <Button variant="secondary" size="sm" icon="RefreshCw" disabled={refreshing !== null} onClick={() => void refresh(g.server)}>
                        {refreshing === g.server ? "Refreshing" : "Refresh"}
                      </Button>
                    }
                  />
                  <ul aria-label={`Tools of ${clip(g.server, 60)}`} className="flex flex-col divide-y divide-border rounded-xl border border-border bg-card">
                    {g.tools.map((t) => (
                      <li key={t.id}>
                        <Button
                          variant="ghost"
                          size="sm"
                          aria-current={picked === t.id ? "true" : undefined}
                          className={`h-auto w-full flex-col items-start gap-1 whitespace-normal px-3 py-2 text-left sm:px-4 ${picked === t.id ? "bg-secondary" : ""}`}
                          onClick={() => setPicked(t.id)}
                        >
                          <span className="flex flex-wrap items-center gap-2">
                            <span className="break-all text-sm font-medium text-foreground">{clip(t.tool, 64)}</span>
                            <Badge tone={t.changed ? "warning" : "success"} size="xs">{stateWords(t)}</Badge>
                          </span>
                          <span dir="ltr" className="line-clamp-2 break-words text-xs font-normal text-muted-foreground [overflow-wrap:anywhere]">{t.preview || "No description."}</span>
                        </Button>
                      </li>
                    ))}
                  </ul>
                </section>
              ))}
            </div>
            <div ref={detailRef} className="scroll-mt-2 lg:col-span-2">
              {row ? (
                <ToolDetail
                  key={row.id}
                  tool={row}
                  mayApprove={canApprove(row, access.capabilities)}
                  onApprove={() => { setRefusal(null); setNotice(null); setOfferRefresh(null); setAsking(row); }}
                />
              ) : (
                <EmptyState icon="MousePointerClick" message="Select a tool to read its whole text." />
              )}
            </div>
          </div>
        ) : null}
      </div>
      {copy ? (
        <ConfirmDialog
          open
          title={copy.title}
          body={copy.body}
          confirmLabel={copy.confirmLabel}
          confirmVariant="primary"
          icon="Check"
          busy={busy}
          onConfirm={() => void confirm()}
          onCancel={() => setAsking(null)}
        >
          <div className="space-y-1">
            <p className="break-all text-xs font-medium text-foreground">{copy.server}</p>
            <p className="break-all text-xs font-medium text-foreground">{copy.tool}</p>
          </div>
        </ConfirmDialog>
      ) : null}
    </div>
  );
}
