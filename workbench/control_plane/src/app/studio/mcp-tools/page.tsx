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
 * A list and a detail, as on `/studio/approvals`. A row is a link, and the
 * pick lives in the address (`?tool=`). The detail (`ToolDetail.tsx`) shows
 * the whole text, and Approve sits below it. No row of the list holds
 * Approve, because a row shows only the start. A text that changes under the
 * member withdraws Approve until the member asks for the new text.
 *
 * ⚠️ The description of a tool is untrusted text from another party. It never
 * goes through HTML or markdown. Approve sends the hash that the member READ,
 * and never a hash that the browser made.
 */

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useRef, useState } from "react";

import { useAccess } from "@/components/AccessProvider";
import { AppTopBar } from "@/components/AppTopBar";
import { EmptyState } from "@/components/EmptyState";
import { PageHeader } from "@/components/PageHeader";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { SkeletonRows } from "@/components/ui/Skeleton";
import { hasCapability } from "@/lib/access";
import { approveTool, listMcpTools, refreshServer } from "@/lib/studio/mcpToolsApi";
import {
  NO_MANAGE,
  NOT_READ_NOTE,
  NOT_READ_YET,
  NO_SERVERS,
  STALE_NOTE,
  afterReread,
  approveOutcome,
  canApprove,
  changedUnder,
  clip,
  confirmCopy,
  groupByServer,
  stateWords,
  toolHref,
  type McpTool,
  type Seen,
} from "@/lib/studio/mcpToolsModel";

import { ToolDetail } from "./ToolDetail";

type Load =
  | { kind: "loading" }
  | { kind: "refused"; detail: string }
  | { kind: "error"; detail: string }
  | { kind: "ready"; tools: McpTool[]; stale: boolean; unlisted: string[] };

function McpTools() {
  const { access } = useAccess();
  const manage = hasCapability(access, "integrations:manage");
  const [load, setLoad] = useState<Load>({ kind: "loading" });
  const [asking, setAsking] = useState<McpTool | null>(null);
  const [busy, setBusy] = useState(false);
  const [refreshing, setRefreshing] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [refusal, setRefusal] = useState<string | null>(null);
  const [offerRefresh, setOfferRefresh] = useState<string | null>(null);
  // True while a read of the list runs. Approve is off then.
  const [reading, setReading] = useState(false);
  const picked = useSearchParams().get("tool");
  // The text that the member opened. A read again never moves it.
  const [seen, setSeen] = useState<Seen | null>(null);
  const detailRef = useRef<HTMLDivElement | null>(null);

  // True when the list was read again.
  const read = useCallback(async (): Promise<boolean> => {
    setReading(true);
    const r = await listMcpTools();
    setReading(false);
    if (r.ok) setLoad({ kind: "ready", ...r.data });
    else if (r.status === 403 || r.status === 404) setLoad({ kind: "refused", detail: r.detail });
    else setLoad({ kind: "error", detail: r.detail });
    return r.ok;
  }, []);

  useEffect(() => {
    let live = true;
    void listMcpTools().then((r) => {
      if (!live) return;
      if (r.ok) setLoad({ kind: "ready", ...r.data });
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
    if (r.ok) setNotice(`${clip(server, 60)}: ${r.data.tools} tools read.`);
    else setRefusal(r.detail);
    await read();
    setRefreshing(null);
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
  const groups = load.kind === "ready" ? groupByServer(load.tools, load.unlisted) : [];
  const row = load.kind === "ready" ? (load.tools.find((t) => t.id === picked) ?? null) : null;
  // A new pick opens the text as it is now. A read again keeps what the member opened.
  if (row && seen?.id !== row.id) setSeen({ id: row.id, hash: row.textHash });
  const changed = changedUnder(seen, row);
  // A pick shows its detail from the top, at each width, so no member starts at Approve.
  const rowId = row?.id ?? null;
  useEffect(() => {
    if (rowId) detailRef.current?.scrollIntoView({ block: "start" });
  }, [rowId]);
  // The change shows at the top of the detail, so the member starts from there.
  useEffect(() => {
    if (changed) detailRef.current?.scrollIntoView({ block: "start" });
  }, [changed]);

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
            <div className="flex min-w-0 flex-col border-b border-border lg:border-b-0 lg:border-r">
              {groups.map((g) => (
                <section key={g.server} aria-label={`Server ${clip(g.server, 60)}`} className="flex flex-col gap-2 p-3 sm:p-4">
                  <PageHeader
                    wrapTitle
                    title={clip(g.server, 60)}
                    subtitle={
                      load.kind === "ready" && load.unlisted.includes(g.server)
                        ? NOT_READ_YET
                        : `${g.tools.length} ${g.tools.length === 1 ? "tool" : "tools"}`
                    }
                    actions={
                      <Button variant="secondary" size="sm" icon="RefreshCw" disabled={refreshing !== null} onClick={() => void refresh(g.server)}>
                        {refreshing === g.server ? "Refreshing" : "Refresh"}
                      </Button>
                    }
                  />
                  {g.tools.length === 0 ? <p className="text-xs text-muted-foreground">{NOT_READ_NOTE}</p> : null}
                  {g.tools.length > 0 ? <ul aria-label={`Tools of ${clip(g.server, 60)}`} className="flex flex-col divide-y divide-border rounded-xl border border-border bg-card">
                    {g.tools.map((t) => (
                      <li key={t.id}>
                        <Link
                          href={toolHref(t.id)}
                          scroll={false}
                          aria-current={picked === t.id ? "true" : undefined}
                          className={`cc-control flex min-w-0 flex-col gap-1 px-3 py-2 hover:bg-secondary sm:px-4 ${picked === t.id ? "bg-secondary" : ""}`}
                        >
                          <span className="flex min-w-0 flex-wrap items-center gap-2">
                            <span className="min-w-0 break-all text-sm font-medium text-foreground">{clip(t.tool, 64)}</span>
                            <Badge tone={t.changed ? "warning" : "success"} size="xs">{stateWords(t)}</Badge>
                          </span>
                          <span dir="ltr" className="line-clamp-2 min-w-0 break-words text-xs text-muted-foreground [overflow-wrap:anywhere]">{t.preview || "No description."}</span>
                        </Link>
                      </li>
                    ))}
                  </ul> : null}
                </section>
              ))}
            </div>
            <div ref={detailRef} className="min-w-0 scroll-mt-2 lg:col-span-2">
              {row ? (
                <ToolDetail
                  // A new text is a new element, so no focus stays on a button that now approves other text.
                  key={`${row.id}:${row.textHash}`}
                  tool={row}
                  mayApprove={canApprove(row, access.capabilities)}
                  changed={changed}
                  waiting={reading || busy || refreshing !== null}
                  onShowNew={() => { setSeen({ id: row.id, hash: row.textHash }); detailRef.current?.scrollIntoView({ block: "start" }); }}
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

export default function McpToolsPage() {
  return (
    <Suspense fallback={null}>
      <McpTools />
    </Suspense>
  );
}
