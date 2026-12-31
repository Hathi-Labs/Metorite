"use client";

/**
 * /studio/approvals — the approval of a Studio app version for the org
 * (WS-STU J2b-4b, `ai_studio_rows/J2b-4b.md`).
 *
 * A holder of `studio:publish` lands here from the Needs-you row of J2b-4a.
 * `?pkg=<uuid>&v=<n>` opens one pending version. The holder reads the manifest
 * as data and approves or rejects it through the J2b-1 routes
 * (`lib/studio/approvalsApi.ts`). The page sits under the same `/studio` gate
 * as the library: the nav pane `feature` and the `STUDIO_ORGS` switch of the
 * gateway. It is a sub-page of Studio and not a new app.
 *
 * SBX-6d (`agent_sandbox.md` §12.7): the page also reads the code of the
 * selected version (`readToolVersion`, the SBX-6c route). A code version shows
 * its files, scopes, packages and last runs, and its approve sends the
 * `files_sha256` of the files on screen (`approveHash`). A 404 of that read
 * means that the version is decided, so the list loads again once. Any other
 * failure shows "Try again", which moves `seq`: the list and the code read
 * load again, and Approve waits for the new read.
 *
 * CONN-2: with `STUDIO_CONNECTION_READS_ORGS` on, the list also names the
 * accounts of each version, and the approved versions whose account waits. The
 * approve of a version with an open account is `POST .../approval/account`,
 * which approves the version and the account in one step on the server.
 *
 * ⚠️ The manifest and the files are untrusted text. They draw as plain text in
 * a `<pre>` and `<span>`. They never go through HTML or markdown.
 */

import { Suspense, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useSession } from "next-auth/react";

import { AppTopBar } from "@/components/AppTopBar";
import { EmptyState } from "@/components/EmptyState";
import Button from "@/components/ui/Button";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { SkeletonRows } from "@/components/ui/Skeleton";
import {
  approveAccount,
  approveVersion,
  listApprovals,
  readToolVersion,
  rejectVersion,
  type ApprovalReply,
  type ReviewAnswer,
} from "@/lib/studio/approvalsApi";
import {
  accountPicks,
  approvalRows,
  approveHash,
  clip,
  confirmCopy,
  doneWords,
  parseSelection,
  pickRow,
  reloadsAfter,
  scrollsToDetail,
  selectionHref,
  type Chosen,
  type PendingApproval,
  type ToolLoad,
} from "@/lib/studio/approvalsModel";

import { ApprovalDetail } from "./ApprovalDetail";

/** The `lg` breakpoint, where the detail sits beside the list. */
const WIDE = "(min-width: 1024px)";

type Load =
  | { kind: "loading" }
  | { kind: "refused"; detail: string }
  | { kind: "error"; detail: string }
  | { kind: "ready"; rows: PendingApproval[]; truncated: boolean };

function Approvals() {
  const router = useRouter();
  const params = useSearchParams();
  const { data: session } = useSession();
  const me = session?.user?.email ?? null;
  const [load, setLoad] = useState<Load>({ kind: "loading" });
  const [asking, setAsking] = useState<"approve" | "reject" | null>(null);
  const [busy, setBusy] = useState(false);
  const [refusal, setRefusal] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);

  const [seq, setSeq] = useState(0);
  const [nudge, setNudge] = useState(0);
  useEffect(() => {
    let live = true;
    void listApprovals().then((r) => {
      if (!live) return;
      if (r.ok) setLoad({ kind: "ready", rows: approvalRows(r.data), truncated: r.data.truncated || r.data.accounts_truncated === true });
      else if (r.status === 403 || r.status === 404) setLoad({ kind: "refused", detail: r.detail });
      else setLoad({ kind: "error", detail: r.detail });
    });
    return () => { live = false; };
  }, [seq, nudge]);

  const sel = parseSelection(params.get("pkg"), params.get("v"));
  const rows = load.kind === "ready" ? load.rows : [];
  const row = pickRow(rows, sel);

  // The code of the selected version. The key holds the version that the
  // answer belongs to, so a late answer of another row never shows.
  const [tool, setTool] = useState<{ key: string; load: ToolLoad } | null>(null);
  const rowPkg = row?.package_id ?? null;
  const rowV = row?.version ?? null;
  const accountOnly = row?.account_only === true;
  const toolKey = rowPkg && rowV ? `${rowPkg}:${rowV}:${seq}` : null;
  useEffect(() => {
    if (!rowPkg || !rowV) return;
    const key = `${rowPkg}:${rowV}:${seq}`;
    let live = true;
    void readToolVersion(rowPkg, rowV).then((r) => {
      if (!live) return;
      if (r.ok) setTool({ key, load: { kind: "ready", review: r.data } });
      // An approved version has no code that waits, so a 404 is the normal answer.
      else if (accountOnly && r.status === 404) setTool({ key, load: { kind: "none" } });
      else {
        setTool({ key, load: { kind: "error", detail: r.detail } });
        // A 404 means that the version is decided or gone. The list loads
        // again, and the tool read does not, so a stale row cannot loop.
        if (r.status === 404) setNudge((n) => n + 1);
      }
    });
    return () => { live = false; };
  }, [rowPkg, rowV, accountOnly, seq]);
  const toolLoad: ToolLoad = tool && tool.key === toolKey ? tool.load : { kind: "loading" };

  // Below lg the detail sits under the list. A deep link or a pick brings it
  // into view once. A reload of the same selection does not pull the page back.
  const detailRef = useRef<HTMLDivElement | null>(null);
  const scrolledTo = useRef<string | null>(null);
  const rowKey = row ? `${row.package_id}:${row.version}` : null;
  useEffect(() => {
    const wide = typeof window !== "undefined" && window.matchMedia(WIDE).matches;
    if (!scrollsToDetail(rowKey, scrolledTo.current, wide)) return;
    scrolledTo.current = rowKey;
    detailRef.current?.scrollIntoView({ block: "start" });
  }, [rowKey]);

  // The account that the member chose, for the open row only.
  const [picks, setPicks] = useState<{ key: string | null; chosen: Chosen }>({ key: null, chosen: {} });
  const chosen: Chosen = picks.key === rowKey ? picks.chosen : {};

  /** The approve of the open row: the version alone, or each open account of it. */
  async function approve(r: PendingApproval): Promise<ApprovalReply<ReviewAnswer>> {
    const hash = approveHash(toolLoad);
    const accounts = accountPicks(r, chosen);
    if (accounts.length === 0) return approveVersion(r.package_id, r.version, hash);
    let last: ApprovalReply<ReviewAnswer> | null = null;
    for (const pick of accounts) {
      last = await approveAccount(r.package_id, r.version, pick, hash);
      if (!last.ok) return last;
    }
    return last as ApprovalReply<ReviewAnswer>;
  }

  async function confirm() {
    if (!row || !asking) return;
    setBusy(true);
    const r: ApprovalReply<ReviewAnswer> = asking === "approve"
      ? await approve(row)
      : await rejectVersion(row.package_id, row.version);
    setBusy(false);
    setAsking(null);
    if (r.ok) {
      setRefusal(null);
      setDone(doneWords(row, r.data.review_status));
      router.replace("/studio/approvals");
    } else {
      setRefusal(r.detail);
    }
    // A 409 means another member decided first. The list loads again, so the
    // decided row and its buttons go.
    // An approve of two accounts can stop after the first, so it always loads again.
    if (reloadsAfter(r) || (asking === "approve" && accountPicks(row, chosen).length > 0)) setSeq((n) => n + 1);
  }

  const copy = row && asking ? confirmCopy(asking, row, chosen) : null;

  return (
    <div className="flex h-full flex-col">
      <AppTopBar title="Approvals" subtitle="Studio" back={{ href: "/studio", label: "Back to Studio" }} />
      <div className="flex-1 overflow-y-auto">
        {done ? <p role="status" className="px-3 pt-3 text-xs text-foreground sm:px-4">{done}</p> : null}
        {refusal ? <p role="alert" className="px-3 pt-3 text-xs text-destructive sm:px-4">{refusal}</p> : null}
        {load.kind === "loading" ? <SkeletonRows count={4} /> : null}
        {load.kind === "refused" ? (
          <p role="alert" className="p-3 text-sm text-foreground sm:p-4">{load.detail}</p>
        ) : null}
        {load.kind === "error" ? (
          <div className="flex flex-col items-center gap-2 p-6 text-center">
            <p role="alert" className="text-sm text-destructive">{load.detail}</p>
            <Button variant="secondary" size="sm" onClick={() => { setLoad({ kind: "loading" }); setSeq((n) => n + 1); }}>Try again</Button>
          </div>
        ) : null}
        {load.kind === "ready" && rows.length === 0 ? (
          <EmptyState icon="CheckCircle" message="No app waits for your approval." hint="A new request shows here and in Needs you." />
        ) : null}
        {load.kind === "ready" && rows.length > 0 ? (
          <div className="grid grid-cols-1 lg:grid-cols-3">
            <ul aria-label="Versions that wait" className="flex flex-col divide-y divide-border border-b border-border lg:border-b-0 lg:border-r">
              {rows.map((r) => {
                const on = row === r;
                return (
                  <li key={`${r.package_id}:${r.version}`}>
                    <Link
                      href={selectionHref(r.package_id, r.version)}
                      aria-current={on ? "true" : undefined}
                      className={`cc-control flex flex-col gap-0.5 px-3 py-2 hover:bg-secondary sm:px-4 ${on ? "bg-secondary" : ""}`}
                    >
                      <span className="truncate text-sm font-medium text-foreground">{clip(r.name) || "An app"}, version {r.version}</span>
                      <span className="truncate text-xs text-muted-foreground">{r.account_only ? "Its account waits" : `Asked by ${clip(r.requested_by) || "unknown"}`}</span>
                    </Link>
                  </li>
                );
              })}
              {load.kind === "ready" && load.truncated ? (
                <li className="px-3 py-2 text-xs text-muted-foreground sm:px-4">The list shows the oldest requests first. More wait.</li>
              ) : null}
            </ul>
            <div ref={detailRef} className="scroll-mt-2 lg:col-span-2">
              {row ? (
                <ApprovalDetail row={row} me={me} tool={toolLoad} onRetryTool={() => setSeq((n) => n + 1)} chosen={chosen} onChoose={(provider, id) => setPicks({ key: rowKey, chosen: { ...chosen, [provider]: id } })} onAct={(m) => { setRefusal(null); setDone(null); setAsking(m); }} />
              ) : (
                <EmptyState
                  icon="MousePointerClick"
                  message={sel ? "That version does not wait for an approval." : "Select a version to read it."}
                  hint={sel ? "It may be decided already. Pick one from the list." : undefined}
                />
              )}
            </div>
          </div>
        ) : null}
      </div>
      {copy ? (
        <ConfirmDialog
          open
          title={copy.title}
          subject={row ? clip(row.name) : null}
          body={copy.body}
          confirmLabel={copy.confirmLabel}
          confirmVariant={asking === "reject" ? "destructive" : "primary"}
          icon={asking === "reject" ? "X" : "Check"}
          busy={busy}
          onConfirm={() => void confirm()}
          onCancel={() => setAsking(null)}
        />
      ) : null}
    </div>
  );
}

export default function ApprovalsPage() {
  return (
    <Suspense fallback={null}>
      <Approvals />
    </Suspense>
  );
}
