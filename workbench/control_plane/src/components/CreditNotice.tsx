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
import NoticeBar from "@/components/NoticeBar";
import { formatCredits } from "@/app/settings/billing/lib/billing";

/** How often an open page asks again. Only while a notice can appear. */
const AGAIN_MS = 5 * 60_000;

export type CreditNoticeBody = {
  creditNotice?: "low" | "out" | null;
  creditContact?: string | null;
  credits?: { balanceCredits?: number };
};

export type CreditNoticeContent = {
  tone: "info" | "warn";
  text: string;
  cta: { label: string; href: string };
};

/** What to say, or null for nothing. Pure, so the words have a test. */
export function creditNoticeFor(body: CreditNoticeBody | null): CreditNoticeContent | null {
  const word = body?.creditNotice;
  if (word !== "low" && word !== "out") return null;
  const contact = body?.creditContact?.trim();
  const cta = contact
    ? { label: `Email ${contact}`, href: `mailto:${contact}` }
    : { label: "See billing", href: "/settings/billing" };
  if (word === "out") {
    return {
      tone: "warn",
      text: "Your AI credits are used up. Get more credits to keep AI working.",
      cta,
    };
  }
  const left = Math.max(0, body?.credits?.balanceCredits ?? 0);
  return {
    tone: "info",
    text: `Your AI credits are low: ${formatCredits(left)} left. AI stops when they are used up.`,
    cta,
  };
}

export default function CreditNotice() {
  const { access, loading } = useAccess();
  const admin = !loading && access.authenticated && access.is_admin;
  const [body, setBody] = useState<CreditNoticeBody | null>(null);

  useEffect(() => {
    if (!admin) return;
    let live = true;
    let again = true; // until one read says that the limit is off
    let timer: ReturnType<typeof setTimeout> | undefined;
    const read = async () => {
      try {
        const r = await fetch("/api/billing/summary", { cache: "no-store" });
        const next = r.ok ? ((await r.json()) as CreditNoticeBody) : null;
        if (!live) return;
        if (next) {
          setBody(next);
          // No word at all means that the limit is off, so do not ask again.
          again = "creditNotice" in next;
        }
      } catch {
        // A notice that cannot load is no news. The page stays as it is.
      }
      // A failed read does not end the reads.
      if (live && again) timer = setTimeout(() => void read(), AGAIN_MS);
    };
    void read();
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [admin]);

  const content = admin ? creditNoticeFor(body) : null;
  return content ? <NoticeBar {...content} /> : null;
}
