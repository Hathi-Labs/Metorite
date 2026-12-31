"use client";

/**
 * The three first asks on My Day (WS-OB OB-10, `onboarding.md` §12.2). A click
 * opens the assistant in a new chat and sends the ask. The same asks show in
 * the empty chat (`AgentChat.tsx`).
 *
 * They leave when the member first writes to the assistant, and they give way
 * to a feed card that needs an act, and to an open chat (`asksShowOnMyDay`). They need the
 * chat-first flag, because only that surface writes the first-message mark.
 */
import { useState } from "react";

import SuggestionPills from "@/components/SuggestionPills";
import type { StarterCard } from "@/lib/starterPills";

import { openAssistant, useAssistant } from "./assistant";
import { useHasChats } from "./ChatNudge";
import { chatFirstOn } from "./chatFlag";
import { asksShowOnMyDay } from "./firstAsksModel";
import { useNudgeRetiredHere, useShellPrefs } from "./shellPrefs";
import { useFirstAsks } from "./useFirstAsks";
import { useWelcomeOpen } from "./welcomeSteps";

export default function FirstAsks({
  cards,
  className = "",
}: {
  /** The feed's cards. `null`: the feed is off. `undefined`: it has not answered. */
  cards: readonly StarterCard[] | null | undefined;
  className?: string;
}) {
  const [chatFirst] = useState(() => chatFirstOn());
  const asks = useFirstAsks(chatFirst);
  const { fresh } = useShellPrefs();
  const retiredHere = useNudgeRetiredHere();
  const welcomeOpen = useWelcomeOpen();
  const { open: assistantOpen } = useAssistant();
  const ready = Boolean(asks?.length);
  // The chat list is read only for a member whose mark is empty.
  const hasChats = useHasChats(ready && fresh?.chat_first_message_at === null);
  const shows = asksShowOnMyDay({
    ready,
    firstMessageAt: fresh?.chat_first_message_at,
    retiredHere,
    hasChats,
    welcomeOpen,
    assistantOpen,
    cards,
  });
  if (!shows || !asks) return null;
  return (
    <div className={className} data-testid="first-asks">
      <SuggestionPills
        suggestions={asks.map((a) => ({ label: a.label, message: a.message }))}
        onPick={(text) => openAssistant({ text, fresh: true, example: true })}
        align="start"
      />
    </div>
  );
}
