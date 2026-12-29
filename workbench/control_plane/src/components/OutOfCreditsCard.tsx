"use client";

/**
 * The chat says that the AI credits are used up (task 7139).
 *
 * Nothing failed, so it is a calm notice and not an error: no reference, no raw
 * text and no Copy. An admin gets "Add credits", and a member gets "Ask an
 * admin". It shows only while the Console says that the limit is on. With no limit
 * (Metorite), the card stays the one that it was.
 *
 * Fence: `components/outOfCreditsCard.test.ts`.
 */

import { useEffect, useState, type ReactNode } from "react";

import { useAccess } from "@/components/AccessProvider";
import AddCredits from "@/components/AddCredits";
import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { CREDITS_CHANGED, limitOn, sendAsk, type CreditState } from "@/lib/creditAsk";
import { RUN_ERROR_WORDS } from "@/lib/runErrors";

export type AskStep = "ready" | "busy" | "sent" | "failed";

/** Pure, so a test can draw each case. */
export function OutOfCreditsView({
  admin,
  state,
  step = "ready",
  onAsk,
}: {
  admin: boolean;
  state: CreditState | null;
  step?: AskStep;
  onAsk?: () => void;
}) {
  const on = limitOn(state);
  // An old card stays in the chat after a top-up. It must not say "used up" then.
  const back = on && state?.creditNotice !== "out";
  return (
    <div
      data-chat-error-card
      data-tone="notice"
      data-code="credits"
      role="status"
      className="w-full min-w-0 max-w-full rounded-lg border border-border bg-secondary/50 px-3 py-2.5 glass:glass-card-tile glass:rounded-[16px] glass:p-3"
    >
      <p className="flex items-center gap-1.5 text-xs font-semibold text-foreground">
        <Icon name="Info" size={14} className="shrink-0 text-muted-foreground" />
        {back ? "AI works again" : RUN_ERROR_WORDS.credits.title}
      </p>
      <p className="mt-1 text-xs leading-relaxed text-muted-foreground wrap-anywhere">
        {back
          ? "Your organization has AI credits. Send your message again."
          : admin
            ? "Your organization is out of AI credits. Add credits to use AI again. Your message is saved."
            : RUN_ERROR_WORDS.credits.body}
      </p>
      {on && !back && state && (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          {admin ? (
            <AddCredits state={state} />
          ) : step === "sent" ? (
            <span className="text-xs text-muted-foreground">Your admins see that you asked.</span>
          ) : (
            <>
              <Button size="sm" variant="secondary" loading={step === "busy"} onClick={onAsk}>
                Ask an admin
              </Button>
              {step === "failed" && (
                <span role="alert" className="text-xs text-muted-foreground">
                  The request did not go. Try again in a minute.
                </span>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}

/** `before` is the card for a company with no credit limit. */
export default function OutOfCreditsCard({ before }: { before: ReactNode }) {
  const { access, loading } = useAccess();
  const [state, setState] = useState<CreditState | null>(null);
  const [read, setRead] = useState(false);
  const [step, setStep] = useState<AskStep>("ready");
  useEffect(() => {
    let live = true;
    const load = async () => {
      const r = await fetch("/api/billing/summary", { cache: "no-store" }).catch(() => null);
      const body = r?.ok ? ((await r.json().catch(() => null)) as CreditState | null) : null;
      if (!live) return;
      if (body) setState(body);
      setRead(true);
    };
    void load();
    window.addEventListener(CREDITS_CHANGED, load);
    return () => {
      live = false;
      window.removeEventListener(CREDITS_CHANGED, load);
    };
  }, []);
  const ask = async () => {
    setStep("busy");
    setStep((await sendAsk("credit-ask")) === null ? "sent" : "failed");
  };
  // Unseen until the answer comes, so the wrong card never flashes.
  if (!limitOn(state)) return <div className={read ? undefined : "invisible"}>{before}</div>;
  return (
    <OutOfCreditsView
      admin={!loading && access.is_admin}
      state={state}
      step={step}
      onAsk={() => void ask()}
    />
  );
}
