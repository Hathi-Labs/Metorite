"use client";

/**
 * The range of the first import, the step before the sign-in (WS-17 EM-T6d
 * item 2, D-EM-10).
 *
 * Task 5225: IMAP draws it before its connect form, and "Import older mail"
 * draws it in a dialog for a connected IMAP mailbox. Each caller gives its
 * words. There is one range control, so do not add a second one.
 *
 * `ConnectChoices` draws it in place of the provider list, so the empty state
 * and the add-account dialog show the same step. It holds no state. The
 * caller owns the chosen range, and "Continue" starts the sign-in.
 *
 * The choices are a radio group of `Button`s, the worked pattern of
 * `projects/components/SpaceSettings.tsx`: `selected` draws the state, and
 * `role="radio"` with `aria-checked` names it.
 *
 * Focus: when the step opens, the checked choice takes focus, so a keyboard
 * starts where the member's range is. `ConnectChoices` puts focus back on
 * the provider after "Back". `Button` takes no `ref`, so the step finds the
 * checked choice inside a plain wrapper.
 *
 * ⚠️ Arrow keys do not move between the choices. Tab does. Arrow keys belong
 * in a shared radio-group primitive, because `SpaceSettings.tsx` has the same
 * gap. That is a follow-up, not a local fix here.
 */

import { useEffect, useId, useRef } from "react";
import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import {
  CONNECT_PROVIDERS,
  IMPORT_RANGE_CHOICES,
  rangeStepCopy,
  type ImportRangeChoice,
  type RangeStepCopy,
  type RangeStepProvider,
} from "../lib/connect";

export function ImportRangeStep({
  provider,
  months,
  onChange,
  onBack,
  onContinue,
  copy = rangeStepCopy(provider),
  choices = IMPORT_RANGE_CHOICES,
  busy = false,
}: {
  provider: RangeStepProvider;
  months: number;
  onChange: (months: number) => void;
  onBack: () => void;
  onContinue: () => void;
  copy?: RangeStepCopy;
  choices?: readonly ImportRangeChoice[];
  /** The caller saves the range now. */
  busy?: boolean;
}) {
  const p = CONNECT_PROVIDERS.find((c) => c.id === provider);
  const titleId = useId();
  const groupRef = useRef<HTMLDivElement>(null);

  // Mount only. A click on a choice already moves focus to that choice.
  useEffect(() => {
    groupRef.current?.querySelector<HTMLButtonElement>('[role="radio"][aria-checked="true"]')?.focus();
  }, []);

  return (
    <section aria-labelledby={titleId} className="flex flex-col gap-3">
      <div className="flex items-start gap-3">
        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary">
          <Icon name={p?.icon ?? (provider === "imap" ? "Server" : "Mail")} size={18} />
        </span>
        <div className="min-w-0 flex-1">
          <h3 id={titleId} className="text-sm font-medium text-foreground">
            {copy.title}
          </h3>
          <p className="mt-0.5 text-xs text-muted-foreground">{copy.body}</p>
        </div>
      </div>

      {/* "Only new mail" takes the first row, then two rows of three. */}
      <div ref={groupRef} role="radiogroup" aria-labelledby={titleId} className="grid grid-cols-3 gap-1.5">
        {choices.map((c) => (
          <Button
            key={c.months}
            variant="secondary"
            size="sm"
            role="radio"
            aria-checked={c.months === months}
            selected={c.months === months}
            onClick={() => onChange(c.months)}
            className={c.months === 0 ? "col-span-3" : ""}
          >
            {c.label}
          </Button>
        ))}
      </div>

      <div className="flex items-center justify-between gap-2 pt-1">
        <Button variant="ghost" size="sm" icon={copy.backIcon ?? undefined} onClick={onBack} disabled={busy}>
          {copy.back}
        </Button>
        <Button variant="primary" size="sm" onClick={onContinue} loading={busy}>
          {copy.next}
        </Button>
      </div>
    </section>
  );
}
