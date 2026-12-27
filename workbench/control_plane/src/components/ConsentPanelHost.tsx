"use client";

/**
 * Draws the panel before the page of a provider (`onboarding.md` §12.5, OB-16c). Mounted once,
 * in `AppShell`, beside `SubtaskPromptHost`. `lib/consent.ts` holds the words and the question.
 */
import { usePathname } from "next/navigation";
import { useEffect, useState, useSyncExternalStore } from "react";

import { installPressGate } from "@/app/tasks/components/SubtaskPromptHost";
import ConfirmDialog from "@/components/ui/ConfirmDialog";
import { answerConsent, consentAsked, consentWords, subscribeConsent, type ConsentSurface } from "@/lib/consent";

export default function ConsentPanelHost() {
  const surface = useSyncExternalStore(subscribeConsent, consentAsked, () => null);
  // The points stay while the dialog closes, as `ConfirmDialog` holds its own words.
  const [held, setHeld] = useState<ConsentSurface>("google_calendar");
  if (surface && surface !== held) setHeld(surface);
  // The second press of a double click on Connect answers nothing.
  useEffect(() => installPressGate(window, () => consentAsked() !== null), []);
  // The question belongs to the page that asked. Back or a link ends it with a no.
  const path = usePathname();
  useEffect(() => () => { if (consentAsked()) answerConsent(false); }, [path]);
  const words = consentWords(surface ?? held);
  return (
    <ConfirmDialog
      open={surface !== null}
      title={words.title}
      icon="ShieldCheck"
      body={words.lead}
      confirmLabel={words.confirm}
      cancelLabel="Not now"
      confirmVariant="primary"
      onConfirm={() => answerConsent(true)}
      onCancel={() => answerConsent(false)}
    >
      <dl data-testid="consent-points" className="space-y-2 text-xs">
        {words.points.map((p) => (
          <div key={p.id}>
            <dt className="font-medium text-foreground">{p.label}</dt>
            <dd className="mt-0.5 text-muted-foreground">{p.text}</dd>
          </div>
        ))}
      </dl>
    </ConfirmDialog>
  );
}
