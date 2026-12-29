"use client";

/**
 * The plain-words install dialog (STU-UX-1, task 5592), dark behind
 * `NEXT_PUBLIC_STUDIO_INSTALL_WORDS` (STU-LAND, task 5554, `lib/studio/installWordsFlag.ts`).
 *
 * The owner clicks one button in the app bar, "Install for the team" or "Installed ✓". A dialog
 * opens with six plain rows (`plainSummaryOf`) and every term in plain words behind "Show the
 * detail" (owner decision 2026-12-23: each field with its type, each rule as a sentence). The
 * Install button of the dialog installs, and the dialog then says the result. It holds no list of
 * capabilities: a new key in the answer is a new row of the detail (`lib/studio/installWords.ts`,
 * `sectionsOf`). On an upgrade, the lines of `widens` come first, marked New. The install sends
 * the `consent_hash`, the `version` and the `files_sha256` of the answer on screen
 * (`createInstallFlow` of `installConsent.ts`, the one flow). A 409 `consent_changed` or
 * `version_changed` reads the consent again and asks again, with a short note. A 202 says that the
 * install waits for a review. Where the organization lets the owner approve their own version
 * (STU-CF-1a), the org install installs at once instead.
 *
 * With the flag off, the app page draws `InstallConsent.tsx`, the panel of before. It draws
 * nothing for a member who may not install, and while the read has no answer.
 * Fence: `InstallWords.test.tsx`.
 */
import { useEffect, useRef, useState } from "react";

import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import CollapsibleSection from "@/components/ui/Collapsible";
import Modal from "@/components/ui/Modal";
import {
  CHANGED_LINE, GONE_LINE, INITIAL_VIEW, PENDING_LINE, type ConsentAnswer, type ConsentSection, type InstallFlow, type InstallView,
  actionOf, createInstallFlow,
} from "@/lib/studio/installConsent";
import { emptyLineOf, plainSummaryOf, scopeTitle, sectionsOf, triggerLabel } from "@/lib/studio/installWords";

/**
 * One section of the detail. Each line is a whole sentence in plain words (`sectionsOf`), so a line
 * wraps and is never cut: the member approves each term.
 */
function Section({ section }: { section: ConsentSection }) {
  const { key, label, lines } = section;
  return (
    <div className="grid grid-cols-1 gap-0.5 py-1.5 sm:grid-cols-[11rem_1fr] sm:gap-3" data-consent-row={key}>
      <dt className="text-xs font-medium text-muted-foreground">{label}</dt>
      <dd className="min-w-0 text-sm text-foreground">
        {lines.length === 0 ? (
          <span className="text-xs text-muted-foreground">{emptyLineOf(key)}</span>
        ) : (
          <ul className="flex flex-col gap-0.5">
            {lines.map((l, i) => <li key={i} className="break-words">{l.text}</li>)}
          </ul>
        )}
      </dd>
    </div>
  );
}

/** Draw the backtick spans of a server line as inline code. Everything else stays text. */
function WithCode({ text }: { text: string }) {
  const parts = text.split(/`([^`]+)`/);
  return (
    <>
      {parts.map((p, i) => (i % 2 === 1
        ? <code key={i} className="rounded bg-secondary px-1 font-mono text-xs text-foreground">{p}</code>
        : p))}
    </>
  );
}

/** The six plain rows, then the detail behind "Show the detail". Pure, so the fence draws it for each answer. */
export function ConsentBody({ answer, purpose, labels }: {
  answer: ConsentAnswer; purpose?: string | null; labels?: Record<string, string>;
}) {
  const summary = plainSummaryOf(answer.consent, purpose, labels);
  const sections = sectionsOf(answer.consent);
  return (
    <div className="flex flex-col gap-3">
      <dl className="divide-y divide-border" data-consent-summary>
        {summary.map((row) => (
          <div key={row.key} className="grid grid-cols-1 gap-0.5 py-2 sm:grid-cols-[9rem_1fr] sm:gap-3" data-plain-row={row.key}>
            <dt className="text-xs font-medium text-muted-foreground">{row.label}</dt>
            <dd className="min-w-0 text-sm text-foreground">
              <ul className="flex flex-col gap-0.5">
                {row.lines.map((line, i) => <li key={i} className="break-words">{line}</li>)}
              </ul>
            </dd>
          </div>
        ))}
      </dl>
      <CollapsibleSection label="Show the detail" defaultOpen={false} keepMounted>
        <dl className="divide-y divide-border">
          {sections.map((s) => <Section key={s.key} section={s} />)}
        </dl>
      </CollapsibleSection>
    </div>
  );
}

/** The terms of an install: what the new version adds, why a copy waits, then the plain rows. The share window draws it too (SHARE-3a-2b). */
export function InstallTerms({ answer, purpose, labels }: {
  answer: ConsentAnswer; purpose?: string | null; labels?: Record<string, string>;
}) {
  const widens = answer.widens ?? [];
  return (
    <>
      {widens.length > 0 ? (
        <div className="rounded-lg border border-border bg-secondary/40 p-2.5" aria-label="What the new version adds">
          <h3 className="mb-1 text-xs font-semibold text-foreground">The new version asks for more</h3>
          <ul className="flex flex-col gap-1">
            {widens.map((line, i) => (
              <li key={i} className="flex items-start gap-2 text-sm text-foreground">
                <Badge tone="warning" size="sm">New</Badge>
                <span className="min-w-0 break-words"><WithCode text={line} /></span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {answer.copy_blocked.map((line) => <p key={line} className="text-xs text-muted-foreground" data-copy-blocked>{line}</p>)}
      <ConsentBody answer={answer} purpose={purpose} labels={labels} />
    </>
  );
}

/** The state line under the title of the dialog. */
function stateLine(answer: ConsentAnswer): string {
  const action = actionOf(answer);
  if (answer.installed_version === null) return `Version ${answer.version} is ready to install.`;
  return action.kind === "done"
    ? `Version ${answer.version} is installed.`
    : `Version ${answer.installed_version} is installed. Version ${answer.version} is ready.`;
}

/**
 * What the dialog holds: the notes of the flow, what the new version adds, the plain summary, and
 * the one Install action. It is pure, so the fence draws it for each state (a portal draws nothing
 * on the server).
 */
export function InstallDialogBody({ view, onInstall, onClose, purpose, labels }: {
  view: InstallView; onInstall: () => void; onClose: () => void; purpose?: string | null; labels?: Record<string, string>;
}) {
  const { answer, busy, changed, problem, result } = view;
  if (!answer) return null;
  const action = actionOf(answer);
  const done = action.kind === "done";
  return (
    <div className="flex min-h-0 flex-col" data-install-dialog>
      <div className="flex min-h-0 flex-col gap-3 overflow-y-auto p-4">
        {changed ? <p role="status" className="text-xs text-warning">{CHANGED_LINE}</p> : null}
        {result?.kind === "pending" ? <p role="status" className="text-xs text-foreground">{PENDING_LINE}</p> : null}
        {result?.kind === "installed" ? (
          <p role="status" className="text-xs text-success">
            {result.version === null ? "Installed." : `Installed version ${result.version}.`}
          </p>
        ) : null}
        {problem ? <p role="alert" className="text-xs text-destructive">{problem}</p> : null}
        <InstallTerms answer={answer} purpose={purpose} labels={labels} />
      </div>
      <div className="flex flex-wrap items-center justify-end gap-2 border-t border-border p-3">
        <Button type="button" variant="secondary" size="sm" onClick={onClose}>{done ? "Close" : "Not now"}</Button>
        {done || result?.kind === "pending" ? null : (
          <Button type="button" variant="primary" size="sm" loading={busy} onClick={onInstall}>{action.label}</Button>
        )}
      </div>
    </div>
  );
}

/**
 * The install button of the app bar, and the dialog that it opens. The button reads "Install for the
 * team", or "Installed ✓" when the scope holds this version. The dialog holds the plain summary and
 * the one Install action (`InstallDialogBody`).
 */
export function InstallWordsView({ view, scope, onInstall, open = false, onOpen = () => {}, onClose = () => {}, purpose, labels }: {
  view: InstallView; scope: string; onInstall: () => void;
  open?: boolean; onOpen?: () => void; onClose?: () => void; purpose?: string | null; labels?: Record<string, string>;
}) {
  const { answer, problem } = view;
  if (view.phase === "hidden" || view.phase === "loading") return null;
  if (view.phase === "gone") {
    return <span role="status" className="text-xs text-muted-foreground">{GONE_LINE}</span>;
  }
  if (!answer) {
    return problem ? <p role="alert" className="text-xs text-destructive">{problem}</p> : null;
  }
  const done = actionOf(answer).kind === "done";
  return (
    <>
      <Button type="button" variant={done ? "secondary" : "primary"} size="sm" icon={done ? undefined : "Download"}
        aria-haspopup="dialog" onClick={onOpen}>{triggerLabel(answer, scope)}</Button>
      <Modal open={open} onClose={onClose} title={scopeTitle(scope)} description={stateLine(answer)} size="lg">
        <InstallDialogBody view={view} onInstall={onInstall} onClose={onClose} purpose={purpose} labels={labels} />
      </Modal>
    </>
  );
}

export interface InstallWordsProps {
  /** The package id. */
  pkg: string;
  /** `org` or `group:<slug>`. */
  scope: string;
  /** The line that the app states for itself ("What it does"). Absent: the dialog derives the line from the records. */
  purpose?: string | null;
  /** The label of each object by name, from the manifest. Absent: the name in words. */
  labels?: Record<string, string>;
}

export default function InstallWords({ pkg, scope, purpose, labels }: InstallWordsProps) {
  const [view, setView] = useState<InstallView>(INITIAL_VIEW);
  const [open, setOpen] = useState(false);
  const flow = useRef<InstallFlow | null>(null);
  useEffect(() => {
    const f = createInstallFlow(pkg, scope, { onChange: setView });
    flow.current = f;
    setView(INITIAL_VIEW);
    void f.load();
    return () => { f.dispose(); flow.current = null; };
  }, [pkg, scope]);
  return <InstallWordsView view={view} scope={scope} purpose={purpose} labels={labels} open={open}
    onOpen={() => setOpen(true)} onClose={() => setOpen(false)} onInstall={() => { void flow.current?.install(); }} />;
}
