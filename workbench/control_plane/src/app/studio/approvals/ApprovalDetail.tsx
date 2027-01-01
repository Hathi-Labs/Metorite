/**
 * The detail of one pending version on `/studio/approvals` (WS-STU J2b-4b).
 *
 * The rule of this screen: an approver sees everything that they approve. So
 * the heading wraps and is never cut. Each action names what it uses. Each
 * connection names its account and its scopes. A list that the summary cuts
 * says so and points at the raw manifest, and so does a cut name. The raw
 * manifest shows whole, in a left-to-right block with isolated bidi. Approve
 * turns off when the page cannot show the manifest whole and exactly
 * (`approveBlock`).
 *
 * SBX-6d (`agent_sandbox.md` §12.7 decision 11): a version that holds files
 * is a code package. The detail then shows its files, the scopes of
 * `tool.json`, the pinned packages and the last runs of the package, from the
 * review read. Approve stays off until that read is in, and when it failed
 * (`toolBlock`).
 *
 * CONN-2: a version that reads from a connection of the company shows each
 * connection and whose account it is (`Accounts`), and the approve covers
 * them. A version that is approved already, whose account waits, has "Approve
 * account" and no Reject.
 *
 * BRAIN-10i: a version whose text goes to an outside AI service says so above
 * the summary, with each record type and each field. No cap cuts that list.
 *
 * ⚠️ The manifest and the files are untrusted text. They draw as plain text in
 * a `<pre>` and `<span>`. They never go through HTML or markdown.
 *
 * Fence: `ApprovalDetail.test.ts`.
 */

import { PageHeader } from "@/components/PageHeader";
import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import { CollapsibleSection } from "@/components/ui/Collapsible";
import SelectButton from "@/components/ui/SelectButton";
import {
  accountBlock,
  accountLine,
  accountName,
  ACCOUNTS_HELP,
  ACCOUNTS_TITLE,
  accountWords,
  approveBlock,
  CHOOSE_ACCOUNT,
  chosenAccount,
  clipSummary,
  holdsCode,
  manifestText,
  moreLine,
  needChip,
  needSentence,
  NO_RUNS,
  packageLines,
  runLine,
  scopeWords,
  standing,
  summarizeManifest,
  toolBlock,
  toolFiles,
  toolRetry,
  TOOL_RETRY_LABEL,
  type AccountNeed,
  type Chosen,
  type ConnectionLine,
  type PendingApproval,
  type ToolLoad,
  type ToolReview,
} from "@/lib/studio/approvalsModel";
import { sentSentences } from "@/lib/studio/manifestDiff";

/** BRAIN-10i. The heading over the text that goes to the vendor of the embeddings. */
const SENT_TITLE = "Text that leaves the company";

const when = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleString() : "unknown time");

function More({ n }: { n: number }) {
  return n > 0 ? <p className="text-xs text-muted-foreground">{moreLine(n)}</p> : null;
}

function SummaryList({ title, items, more }: { title: string; items: string[]; more: number }) {
  return (
    <div className="flex flex-col gap-1">
      <h3 className="text-xs font-bold text-foreground">{title}</h3>
      {items.length === 0 ? (
        <p className="text-xs text-muted-foreground">None.</p>
      ) : (
        <ul className="flex flex-col gap-0.5">
          {items.map((t, i) => (
            <li key={i} className="break-words text-xs text-foreground">{t}</li>
          ))}
        </ul>
      )}
      <More n={more} />
    </div>
  );
}

function connectionText(c: ConnectionLine): string {
  const scopes = c.scopes.length > 0 ? `Scopes: ${c.scopes.join(", ")}.` : "No scopes.";
  const more = c.moreScopes > 0 ? ` ${moreLine(c.moreScopes)}` : "";
  return `${c.name || "A connection"}. Uses ${accountWords(c.as)}. ${scopes}${more}`;
}

/** The code of a tool version: the scopes, the packages, the last runs and each file. */
function ToolCode({ review }: { review: ToolReview }) {
  const files = toolFiles(review.files);
  const pins = packageLines(review.packages);
  return (
    <section aria-label="Code of this version" className="flex flex-col gap-3 border-t border-border pt-3">
      <h3 className="text-xs font-bold text-foreground">Code</h3>
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        <dl className="flex flex-col gap-1 text-xs">
          <div><dt className="text-muted-foreground">Read scopes</dt><dd className="break-words text-foreground">{scopeWords(review.scopes?.read)}</dd></div>
          <div><dt className="text-muted-foreground">Write scopes</dt><dd className="break-words text-foreground">{scopeWords(review.scopes?.write)}</dd></div>
        </dl>
        <SummaryList title="Packages" items={pins} more={0} />
      </div>
      <div className="flex flex-col gap-1">
        <h3 className="text-xs font-bold text-foreground">Last runs</h3>
        {review.runs.length === 0 ? (
          <p className="text-xs text-muted-foreground">{NO_RUNS}</p>
        ) : (
          <ul className="flex flex-col gap-0.5">
            {review.runs.map((r, i) => (
              <li key={i} className="break-words text-xs text-foreground">
                {runLine(r)} <span className="text-muted-foreground">{when(r.started_at)}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
      <div className="flex flex-col gap-1">
        <h3 className="text-xs font-bold text-foreground">Files</h3>
        {files.map((f) => (
          <CollapsibleSection key={f.path} label={f.path} icon="FileCode" defaultOpen={false} keepMounted>
            <pre dir="ltr" className="max-h-96 overflow-auto whitespace-pre-wrap break-words [unicode-bidi:isolate] rounded-md border border-border bg-secondary/50 p-2 text-xs text-foreground">
              {f.text}
            </pre>
          </CollapsibleSection>
        ))}
      </div>
    </section>
  );
}

/** The connections that the app reads with: which one, whose account, and its state. */
function Accounts({ needs, chosen, onChoose, act }: {
  needs: AccountNeed[];
  chosen: Chosen;
  onChoose?: (provider: string, connectionId: string) => void;
  /** False for a member who cannot approve: the page shows the accounts and no choice. */
  act: boolean;
}) {
  return (
    <section aria-label={ACCOUNTS_TITLE} className="flex flex-col gap-2 border-y border-border py-3">
      <h3 className="text-xs font-bold text-foreground">{ACCOUNTS_TITLE}</h3>
      <p className="text-xs text-muted-foreground">{ACCOUNTS_HELP}</p>
      <ul className="flex flex-col gap-3">
        {needs.map((n) => {
          const ok = n.state === "approved";
          const picked = chosenAccount(n, chosen);
          const choice = act && !ok && n.accounts.length > 1;
          return (
            <li key={n.provider} className="flex flex-col items-start gap-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="break-words text-sm font-medium text-foreground">{clipSummary(n.label)}</span>
                <Badge tone={ok ? "success" : "warning"} icon={ok ? "Check" : "Clock"}>{needChip(n)}</Badge>
              </div>
              {!ok ? <p className="text-xs text-foreground">{needSentence(n)}</p> : null}
              {choice ? (
                <SelectButton
                  label={`Account for ${clipSummary(n.label)}`}
                  prompt={CHOOSE_ACCOUNT}
                  value={picked?.connection_id ?? ""}
                  widthClass="max-w-full"
                  options={n.accounts.map((a) => ({
                    value: a.connection_id, label: accountName(a, n.accounts), description: accountLine(a),
                  }))}
                  onChange={(id) => onChoose?.(n.provider, id)}
                />
              ) : null}
              {picked && !ok ? <p className="break-words text-xs text-foreground">{accountLine(picked)}</p> : null}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export function ApprovalDetail({ row, me, onAct, tool, onRetryTool, chosen = {}, onChoose }: {
  row: PendingApproval;
  me: string | null;
  onAct: (move: "approve" | "reject") => void;
  /** The review read of this version (SBX-6d). */
  tool: ToolLoad;
  /** Reads the code of this version again, after a failed read. */
  onRetryTool?: () => void;
  /** The account that the member chose for each connection (CONN-2). */
  chosen?: Chosen;
  onChoose?: (provider: string, connectionId: string) => void;
}) {
  const sum = summarizeManifest(row.manifest);
  const raw = manifestText(row.manifest);
  const who = standing(row, me);
  const block = approveBlock(row.manifest, raw) ?? toolBlock(tool) ?? accountBlock(row, chosen);
  const needs = row.accounts ?? [];
  const sent = sentSentences(row.manifest);
  return (
    <section aria-label="Pending version" className="flex flex-col gap-3 p-3 sm:p-4">
      <PageHeader
        wrapTitle
        title={clipSummary(row.name) || "An app"}
        subtitle={row.account_only
          ? `Version ${row.version} is approved. Its account waits for an approval.`
          : `Version ${row.version}. Asked by ${clipSummary(row.requested_by) || "unknown"} on ${when(row.requested_at)}.`}
        actions={
          who.act ? (
            <>
              {row.account_only ? null : <Button variant="secondary" size="sm" icon="X" onClick={() => onAct("reject")}>Reject</Button>}
              <Button variant="primary" size="sm" icon="Check" disabled={block !== null} onClick={() => onAct("approve")}>{row.account_only ? "Approve account" : "Approve"}</Button>
            </>
          ) : null
        }
      />
      {!who.act ? <p className="text-xs text-muted-foreground">{who.reason}</p> : null}
      {who.act && block ? <p role="note" className="text-xs text-muted-foreground">{block}</p> : null}
      {tool.kind === "error" ? <p role="alert" className="text-xs text-destructive">{tool.detail}</p> : null}
      {toolRetry(tool) && onRetryTool ? (
        <div><Button variant="secondary" size="sm" icon="RotateCw" onClick={onRetryTool}>{TOOL_RETRY_LABEL}</Button></div>
      ) : null}
      <dl className="grid grid-cols-1 gap-x-4 gap-y-1 text-xs sm:grid-cols-2">
        <div><dt className="text-muted-foreground">Owner</dt><dd className="break-words text-foreground">{clipSummary(row.owner_email)}</dd></div>
        <div><dt className="text-muted-foreground">Published by</dt><dd className="break-words text-foreground">{clipSummary(row.published_by) || "unknown"}</dd></div>
      </dl>
      {needs.length > 0 ? <Accounts needs={needs} chosen={chosen} onChoose={onChoose} act={who.act} /> : null}
      {sent.length > 0 ? <SummaryList title={SENT_TITLE} items={sent} more={0} /> : null}
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        <div className="flex flex-col gap-2">
          <h3 className="text-xs font-bold text-foreground">Objects and fields</h3>
          {sum.objects.length === 0 ? <p className="text-xs text-muted-foreground">None.</p> : null}
          {sum.objects.map((o, i) => (
            <div key={i} className="flex flex-col gap-0.5">
              <p className="break-words text-xs font-medium text-foreground">{o.name}</p>
              <p className="break-words text-xs text-muted-foreground">
                {o.fields.map((f) => `${f.key} (${f.type})`).join(", ") || "No fields."}
              </p>
              <More n={o.moreFields} />
            </div>
          ))}
          <More n={sum.moreObjects} />
        </div>
        <div className="flex flex-col gap-3">
          <SummaryList
            title="Actions"
            items={sum.actions.map((a) => `${a.title ? `${a.id}: ${a.title}` : a.id}. Uses ${a.uses || "nothing named"}.`)}
            more={sum.moreActions}
          />
          <SummaryList title="Connections" items={sum.connections.map(connectionText)} more={sum.moreConnections} />
          <SummaryList title="Pages" items={sum.pages.map((p) => (p.title ? `${p.id}: ${p.title}` : p.id))} more={sum.morePages} />
        </div>
      </div>
      {tool.kind === "ready" && holdsCode(tool.review) ? <ToolCode review={tool.review} /> : null}
      <CollapsibleSection label="Raw manifest" icon="FileText" defaultOpen={false} keepMounted>
        {raw.note ? <p role="note" className="pb-1 text-xs text-muted-foreground">{raw.note}</p> : null}
        <pre dir="ltr" className="max-h-96 overflow-auto whitespace-pre-wrap break-words [unicode-bidi:isolate] rounded-md border border-border bg-secondary/50 p-2 text-xs text-foreground">
          {raw.text}
        </pre>
      </CollapsibleSection>
    </section>
  );
}
