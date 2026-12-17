"use client";

/**
 * The start of "set up the CRM in a chat" (CRM-SET SET-2, task 6265,
 * `crm_conversational.md` §15).
 *
 * Three pieces, one set of words (`lib/moduleHelp.ts`):
 *
 * - `SetupStartPanel`: a card on an empty CRM. "Set up my CRM" opens the setup
 *   thread. "I'll set it up myself" closes the card for good, on the server,
 *   for this member. It never blocks the page, and it is no modal and no wizard.
 * - `SetupAskButton`: the same entry point, for CRM Home and the CRM settings.
 * - `NextStepsCards`: three optional, dismissible cards. They show no score, no
 *   red and no progress bar.
 *
 * ⚠️ Each press opens the ONE assistant through `openAssistant`. The CRM builds
 * no chat, no rail and no palette of its own (AGENTS.md rule 10).
 */

import { useState } from "react";

import Button from "@/components/ui/Button";
import { useToast } from "@/components/ui/Toast";
import { closeCrmStart, useShellPrefs } from "@/lib/shell/shellPrefs";

import { helpNames, nextSteps, setupWords, type NextStepId } from "../lib/moduleHelp";
import {
  nextStepsShown,
  openImproveThread,
  openNextStep,
  openSetupThread,
  readAway,
  startPanelShown,
  visibleSteps,
  writeAway,
} from "../lib/setupStart";
import { useRecordCounts, useSetupChatFlag, useSourceLabels } from "../lib/useCrmMode";
import type { SourceLabels } from "../lib/views";

/** The entry point as a button. `improve` words it for a CRM that already has a setup. */
export function SetupAskButton({
  labels,
  improve = false,
  variant = "secondary",
}: {
  labels?: SourceLabels | null;
  improve?: boolean;
  variant?: "primary" | "secondary" | "text";
}) {
  const words = setupWords(helpNames(labels));
  return (
    <Button
      variant={variant}
      size="sm"
      icon="Sparkles"
      data-testid="setup-ask"
      onClick={() => {
        if (improve) openImproveThread();
        else openSetupThread();
      }}
    >
      {improve ? words.improve : words.setUp}
    </Button>
  );
}

/**
 * "Ask Mira to improve my setup", in the CRM settings. It draws nothing for an
 * org off the flag, and nothing in Mirror mode.
 */
export function SetupImproveRow({ mode, labels }: { mode: string | null; labels?: SourceLabels | null }) {
  const flag = useSetupChatFlag(mode === "native");
  if (!flag || mode !== "native") return null;
  return (
    <div data-testid="setup-improve" className="mt-3 flex items-center gap-3 rounded-lg border border-border bg-card px-4 py-3">
      <p className="min-w-0 flex-1 text-xs text-muted-foreground">
        Change your pipelines and stages by chatting. Mira shows each change before she makes it.
      </p>
      <SetupAskButton labels={labels} improve />
    </div>
  );
}

/** The panel itself. `SetupStartPanel` decides whether it shows. */
export function SetupStartCard({
  labels,
  onSelf,
  busy = false,
  quiet = false,
}: {
  labels?: SourceLabels | null;
  onSelf: () => void;
  busy?: boolean;
  /** CRM Home already has its own main button ("New deal"), so this one is secondary there. */
  quiet?: boolean;
}) {
  const words = setupWords(helpNames(labels));
  return (
    <section
      aria-label={words.title}
      data-testid="setup-start"
      data-ux="app"
      className={`${quiet ? "mb-3" : "m-4"} rounded-lg border border-border bg-card p-4`}
    >
      <h2 className="text-sm font-semibold text-foreground">{words.title}</h2>
      <p className="mt-1 max-w-prose text-xs text-muted-foreground">{words.line}</p>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button
          size="sm"
          variant={quiet ? "secondary" : "primary"}
          icon="Sparkles"
          data-testid="setup-start-open"
          onClick={() => {
            openSetupThread();
          }}
        >
          {words.setUp}
        </Button>
        <Button variant="text" size="sm" data-testid="setup-start-self" disabled={busy} onClick={onSelf}>
          {words.self}
        </Button>
      </div>
      <p className="mt-2 text-xs text-muted-foreground">{words.note}</p>
    </section>
  );
}

/**
 * The start panel of an empty CRM. With the flag off, for a member who is not
 * an admin, or once it is closed, it draws nothing.
 */
export function SetupStartPanel({ mode, isAdmin, quiet = false }: { mode: string | null; isAdmin: boolean; quiet?: boolean }) {
  const toast = useToast();
  const shell = useShellPrefs();
  const flag = useSetupChatFlag(mode === "native" && isAdmin);
  const labels = useSourceLabels(flag);
  const counts = useRecordCounts(flag && isAdmin);
  const [busy, setBusy] = useState(false);
  const shown = startPanelShown({
    flag,
    mode,
    isAdmin,
    records: counts.counts ? counts.counts.total : null,
    closedAt: shell.stored?.crm_start_closed_at,
    // `fresh` is the server's answer. A stale browser copy must not open the panel.
    known: shell.fresh !== undefined,
  });
  if (!shown) return null;
  return (
    <SetupStartCard
      labels={labels}
      quiet={quiet}
      busy={busy}
      onSelf={() => {
        setBusy(true);
        closeCrmStart()
          .catch(() => {
            toast.show({
              key: "crm-start-close",
              variant: "error",
              title: "Could not close this card.",
              description: "Nothing changed. Try again.",
            });
          })
          .finally(() => setBusy(false));
      }}
    />
  );
}

/**
 * The Next steps region of CRM Home. Each card is optional. "Not now" puts it
 * away, for this member, on this device.
 */
export function NextStepsCards({
  mode,
  isAdmin,
  labels,
  memberScope,
}: {
  mode: string | null;
  isAdmin: boolean;
  labels?: SourceLabels | null;
  memberScope: string | null;
}) {
  const flag = useSetupChatFlag(mode === "native" && isAdmin);
  const counts = useRecordCounts(flag && isAdmin);
  const shell = useShellPrefs();
  const records = counts.counts ? counts.counts.total : null;
  const panelOpen = startPanelShown({
    flag,
    mode,
    isAdmin,
    records,
    closedAt: shell.stored?.crm_start_closed_at,
    known: shell.fresh !== undefined,
  });
  const [away, setAway] = useState<NextStepId[]>(() => readAway(memberScope));
  if (!nextStepsShown({ flag, mode, isAdmin, records, panelOpen })) return null;
  const names = helpNames(labels);
  const words = setupWords(names);
  const steps = visibleSteps(nextSteps(names), away);
  // Every card is put away: the region goes too, with its heading.
  if (steps.length === 0) return null;
  return (
    <section aria-label={words.nextTitle} data-testid="next-steps" data-ux="app" className="pb-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-foreground">{words.nextTitle}</h2>
          <p className="text-xs text-muted-foreground">{words.nextLine}</p>
        </div>
        <SetupAskButton labels={labels} variant="text" improve={(records ?? 0) > 0} />
      </div>
      <ul className="mt-2 grid gap-2 sm:grid-cols-3">
          {steps.map((step) => (
            <li key={step.id} data-testid={`next-step-${step.id}`} className="flex flex-col gap-2 rounded-lg border border-border bg-card p-3">
              <p className="text-sm font-medium text-foreground">{step.title}</p>
              <p className="flex-1 text-xs text-muted-foreground">{step.line}</p>
              <div className="flex items-center gap-2">
                <Button size="sm" variant="secondary" onClick={() => void openNextStep(step)}>
                  {step.title}
                </Button>
                <Button
                  size="sm"
                  variant="text"
                  aria-label={`${words.dismiss}: ${step.title}`}
                  onClick={() => {
                    const next = [...away, step.id];
                    setAway(next);
                    writeAway(memberScope, next);
                  }}
                >
                  {words.dismiss}
                </Button>
              </div>
            </li>
          ))}
      </ul>
    </section>
  );
}
