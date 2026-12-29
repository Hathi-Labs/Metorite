"use client";

/**
 * The install consent screen (`ai_studio.md` §14 J6, slice J6b-2, task 1426).
 *
 * One shared component. It reads what an install of the app at a scope asks the installer to agree
 * to, and it draws each row of that answer. It holds no list of capabilities: a new key in the
 * answer is a new row (`lib/studio/installConsent.ts`, `sectionsOf`). On an upgrade, the lines of
 * `widens` come first, marked New. The button sends the `consent_hash`, the `version` and the
 * `files_sha256` of the answer on screen. A 409 `consent_changed` reads the consent again and asks
 * again, with a short note. A 202 says that the install waits for a review. Where the organization
 * lets the owner approve their own version (STU-CF-1a), the org install installs at once instead.
 *
 * It draws nothing for a member who may not install, and while the read has no answer.
 * MKT-5 mounts the same component on the store listing page. Fence: `InstallConsent.test.tsx`.
 */
import { useEffect, useRef, useState, type ReactNode } from "react";

import Badge from "@/components/ui/Badge";
import Button from "@/components/ui/Button";
import CollapsibleSection from "@/components/ui/Collapsible";
import {
  INITIAL_RUN_AS_VIEW, RUN_AS_CONSENTED_LINE, RUN_AS_DECLINED_LINE, RUN_AS_WITHDRAWN_LINE, type RunAsFlow, type RunAsView,
  createRunAsFlow, runAsConsentOn, runAsLine,
  CHANGED_LINE, GONE_LINE, INITIAL_VIEW, PENDING_LINE, type ConsentSection, type InstallFlow, type InstallView,
  actionOf, createInstallFlow, emptyLineOf, scopeTitle, sectionsOf,
} from "@/lib/studio/installConsent";

const PANEL = "rounded-xl border border-border bg-card p-3 sm:p-4";

function Section({ section }: { section: ConsentSection }) {
  const { key, label, lines, detail } = section;
  return (
    <div className="grid grid-cols-1 gap-0.5 py-1.5 sm:grid-cols-[10rem_1fr] sm:gap-3" data-consent-row={key}>
      <dt className="text-xs font-medium text-muted-foreground">{label}</dt>
      <dd className="min-w-0 text-sm text-foreground">
        {lines.length === 0 ? (
          <span className="text-xs text-muted-foreground">{emptyLineOf(key)}</span>
        ) : (
          <ul className="flex flex-col gap-0.5">
            {lines.map((l, i) => (
              // A long line (a rule or a shape) shows two lines, and its whole text is the title.
              <li key={i} className="line-clamp-2 break-words" title={`${l.lead ? `${l.lead} ` : ""}${l.text}`}>
                {l.lead ? <span className="font-medium">{l.lead}</span> : null}
                {l.lead && l.text ? " " : null}
                {l.text ? <span className={l.lead ? "text-muted-foreground" : undefined}>{l.text}</span> : null}
              </li>
            ))}
          </ul>
        )}
        {detail ? (
          <div className="mt-1">
            <CollapsibleSection label="Show the detail" defaultOpen={false} keepMounted>
              <pre className="whitespace-pre-wrap break-words font-mono text-xs text-muted-foreground">{detail}</pre>
            </CollapsibleSection>
          </div>
        ) : null}
      </dd>
    </div>
  );
}

/**
 * The fold of the rows. It starts open until the app is installed, and it starts shut after. Base UI reads
 * `defaultOpen` at the mount only, and it warns when a later render changes it. An install ends with a new
 * answer ("done"), so the first value stays. The fold then stays as the member left it. Task 5862.
 */
function AskFold({ startOpen, children }: { startOpen: boolean; children: ReactNode }) {
  const [first] = useState(startOpen);
  return <CollapsibleSection label="What this app asks" defaultOpen={first} keepMounted>{children}</CollapsibleSection>;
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

/** The screen for one view. It is pure, so the fence can draw it for each state. */
export function InstallConsentView({ view, scope, onInstall }: {
  view: InstallView; scope: string; onInstall: () => void;
}) {
  const { answer, busy, changed, problem, result } = view;
  if (view.phase === "hidden" || view.phase === "loading") return null;
  if (view.phase === "gone") {
    return (
      <section aria-label={scopeTitle(scope)} className={PANEL}>
        <h2 className="text-sm font-semibold text-foreground">{scopeTitle(scope)}</h2>
        <p role="status" className="mt-1 text-xs text-muted-foreground">{GONE_LINE}</p>
      </section>
    );
  }
  if (!answer) {
    return problem ? <p role="alert" className="text-xs text-destructive">{problem}</p> : null;
  }
  const action = actionOf(answer);
  const widens = answer.widens ?? [];
  const sections = sectionsOf(answer.consent);
  const state = answer.installed_version === null
    ? `Version ${answer.version} is ready to install.`
    : action.kind === "done"
      ? `Version ${answer.version} is installed.`
      : `Version ${answer.installed_version} is installed. Version ${answer.version} is ready.`;
  return (
    <section aria-label={scopeTitle(scope)} className={PANEL}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <h2 className="text-sm font-semibold text-foreground">{scopeTitle(scope)}</h2>
          <p className="text-xs text-muted-foreground">{state}</p>
        </div>
        {action.kind === "done" || result?.kind === "pending" ? null : (
          <Button type="button" variant="primary" size="sm" loading={busy} onClick={onInstall}>{action.label}</Button>
        )}
      </div>
      {changed ? <p role="status" className="mt-2 text-xs text-warning">{CHANGED_LINE}</p> : null}
      {result?.kind === "pending" ? <p role="status" className="mt-2 text-xs text-foreground">{PENDING_LINE}</p> : null}
      {result?.kind === "installed" ? (
        <p role="status" className="mt-2 text-xs text-success">
          {result.version === null ? "Installed." : `Installed version ${result.version}.`}
        </p>
      ) : null}
      {problem ? <p role="alert" className="mt-2 text-xs text-destructive">{problem}</p> : null}
      {widens.length > 0 ? (
        <div className="mt-3 rounded-lg border border-border bg-secondary/40 p-2.5" aria-label="What the new version adds">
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
      {answer.copy_blocked.map((line) => <p key={line} className="mt-2 text-xs text-muted-foreground" data-copy-blocked>{line}</p>)}
      <div className="mt-3">
        <AskFold startOpen={action.kind !== "done"}>
          <dl className="divide-y divide-border">
            {sections.map((s) => <Section key={s.key} section={s} />)}
          </dl>
        </AskFold>
      </div>
    </section>
  );
}

export interface InstallConsentProps {
  /** The package id. */
  pkg: string;
  /** `org` or `group:<slug>`. */
  scope: string;
}

export default function InstallConsent({ pkg, scope }: InstallConsentProps) {
  const [view, setView] = useState<InstallView>(INITIAL_VIEW);
  const flow = useRef<InstallFlow | null>(null);
  useEffect(() => {
    const f = createInstallFlow(pkg, scope, { onChange: setView });
    flow.current = f;
    setView(INITIAL_VIEW);
    void f.load();
    return () => { f.dispose(); flow.current = null; };
  }, [pkg, scope]);
  return <InstallConsentView view={view} scope={scope} onInstall={() => { void flow.current?.install(); }} />;
}

/**
 * The consent line of the named member (STU-B6c-3). One line names who set the `run_as`, with
 * Consent and Withdraw. It draws nothing while the flag is off, while it loads, and for a member
 * that nobody else named. A failed read draws one sentence and Retry. Same panel, same buttons, no new colour.
 */
export function RunAsConsentView({ view, onConsent, onWithdraw, onRetry }: {
  view: RunAsView; onConsent: () => void; onWithdraw: () => void; onRetry?: () => void;
}) {
  const { wait, busy, problem, done } = view;
  if (view.phase === "error") {
    // Review R4: a failed read says so, and never draws nothing.
    return (
      <section aria-label="Run as you" className={PANEL} data-run-as-consent>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p role="alert" className="min-w-0 text-xs text-destructive">{problem}</p>
          {onRetry ? <Button type="button" variant="secondary" size="sm" onClick={onRetry}>Retry</Button> : null}
        </div>
      </section>
    );
  }
  if (view.phase !== "ready" || !wait) return null;
  return (
    <section aria-label="Run as you" className={PANEL} data-run-as-consent>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="min-w-0 text-sm text-foreground">{runAsLine(wait)}</p>
        <div className="flex items-center gap-2">
          {wait.consented ? (
            <Button type="button" variant="secondary" size="sm" loading={busy} onClick={onWithdraw}>Withdraw</Button>
          ) : (
            <>
              {wait.declined ? null : (
                <Button type="button" variant="secondary" size="sm" disabled={busy} onClick={onWithdraw}>Decline</Button>
              )}
              <Button type="button" variant="primary" size="sm" loading={busy} onClick={onConsent}>Consent</Button>
            </>
          )}
        </div>
      </div>
      {done ? (
        <p role="status" className="mt-2 text-xs text-muted-foreground">
          {done === "consented" ? RUN_AS_CONSENTED_LINE
            : done === "declined" ? RUN_AS_DECLINED_LINE : RUN_AS_WITHDRAWN_LINE}
        </p>
      ) : null}
      {problem ? <p role="alert" className="mt-2 text-xs text-destructive">{problem}</p> : null}
    </section>
  );
}

const RUN_AS_ON = runAsConsentOn(process.env.NEXT_PUBLIC_STUDIO_RUN_AS_CONSENT);

export function RunAsConsent({ pkg, scope, on = RUN_AS_ON, onDone }: {
  pkg: string; scope: string; on?: boolean;
  /** A write succeeded. The page tells the shell to read the needs list again (STU-B6c-3b). */
  onDone?: () => void;
}) {
  const [view, setView] = useState<RunAsView>(INITIAL_RUN_AS_VIEW);
  const flow = useRef<RunAsFlow | null>(null);
  // The latest callback, so a new function from the page does not start a new flow.
  const done = useRef(onDone);
  useEffect(() => { done.current = onDone; }, [onDone]);
  useEffect(() => {
    if (!on) return;
    const f = createRunAsFlow(pkg, scope, { onChange: setView, onDone: () => done.current?.() });
    flow.current = f;
    setView(INITIAL_RUN_AS_VIEW);
    void f.load();
    return () => { f.dispose(); flow.current = null; };
  }, [pkg, scope, on]);
  if (!on) return null;
  return <RunAsConsentView view={view} onConsent={() => { void flow.current?.consent(); }}
    onWithdraw={() => { void flow.current?.withdraw(); }} onRetry={() => { void flow.current?.load(); }} />;
}
