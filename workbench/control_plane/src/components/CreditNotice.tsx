"use client";

/**
 * CreditNotice: tells an admin that the AI credits are low or used up
 * (task 7139). Spec: `operator_console_money.md` §3c.
 *
 * ⚠️ The Console decides "low" and "out" (`credits.credit_notice`), and staff
 * see the same word. Nothing here compares a balance with a number. The Console
 * sends no word while the credit limit is off, and then this draws nothing.
 *
 * It gates nothing. The refusal of a call lives in the Console.
 */

import { useEffect, useState } from "react";

import { useAccess } from "@/components/AccessProvider";
import AddCredits from "@/components/AddCredits";
import NoticeBar from "@/components/NoticeBar";
import { formatCredits } from "@/app/settings/billing/lib/billing";
import { hasCapability } from "@/lib/access";
import { asksText, CREDITS_CHANGED, limitOn, type CreditState } from "@/lib/creditAsk";

/** How often an open page asks again. Only while a notice can appear. */
const AGAIN_MS = 5 * 60_000;

export type CreditNoticeContent = { tone: "info" | "warn"; text: string };

/** What to say, or null for nothing. Pure, so the words have a test. */
export function creditNoticeFor(state: CreditState | null, canBuy = true): CreditNoticeContent | null {
  const word = state?.creditNotice;
  const asked = asksText(state?.creditAsks);
  if (word === "out") {
    return {
      tone: "warn",
      text: [
        "Your AI credits are used up.",
        canBuy ? "Add credits to use AI again." : "Ask an admin to add credits.",
        asked,
      ].filter(Boolean).join(" "),
    };
  }
  if (word !== "low") return null;
  const left = Math.max(0, state?.credits?.balanceCredits ?? 0);
  return {
    tone: "info",
    text: [
      `Your AI credits are low: ${formatCredits(left)} left. AI stops when they are used up.`,
      asked,
    ].filter(Boolean).join(" "),
  };
}

export default function CreditNotice() {
  const { access, loading } = useAccess();
  const admin = !loading && access.authenticated && access.is_admin;
  const [body, setBody] = useState<CreditState | null>(null);

  useEffect(() => {
    if (!admin) return;
    let live = true;
    let again = true; // until one read says that the limit is off
    let timer: ReturnType<typeof setTimeout> | undefined;
    const read = async () => {
      try {
        const r = await fetch("/api/billing/summary", { cache: "no-store" });
        const next = r.ok ? ((await r.json()) as CreditState) : null;
        if (!live) return;
        if (next) {
          setBody(next);
          // No word at all means that the limit is off, so do not ask again.
          again = limitOn(next);
        }
      } catch {
        // A notice that cannot load is no news. The page stays as it is.
      }
      // A failed read does not end the reads.
      clearTimeout(timer);
      if (live && again) timer = setTimeout(() => void read(), AGAIN_MS);
    };
    void read();
    window.addEventListener(CREDITS_CHANGED, read);
    return () => {
      live = false;
      window.removeEventListener(CREDITS_CHANGED, read);
      clearTimeout(timer);
    };
  }, [admin]);

  const canBuy = hasCapability(access, "billing:purchase");
  const content = admin ? creditNoticeFor(body, canBuy) : null;
  if (!content || !body) return null;
  return (
    <NoticeBar {...content} cta={null}>
      <AddCredits state={body} canBuy={canBuy} variant="secondary" />
    </NoticeBar>
  );
}
