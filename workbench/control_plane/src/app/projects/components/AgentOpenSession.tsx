"use client";

/**
 * "Open session" on the run row of the agent block (FORGE-STEER, task 6527):
 * one button with its words, and behind it a popover on a desktop or a bottom sheet on a
 * phone. Nothing else is new on the card.
 */

import { useState } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";

import {
  attachCommand,
  openSessionUrl,
  opensTheSession,
  type AgentReach,
} from "../lib/agentReach";
import { BLOCK_COPY } from "../lib/agentBlockCopy";

import { SheetButton } from "./SheetButton";

export function OpenSessionBody({
  reach,
  externalLink,
  onMessage,
}: {
  reach: AgentReach | null;
  externalLink?: string | null;
  /** Move the cursor to the message box. Absent when the panel draws no box. */
  onMessage?: () => void;
}) {
  const [copied, setCopied] = useState(false);
  const url = openSessionUrl(reach, externalLink);
  const command = attachCommand(reach);

  async function copy() {
    if (!command) return;
    try {
      await navigator.clipboard.writeText(command);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div className="space-y-3 text-xs" data-agent-open-body="">
      <div className="space-y-1">
        <a
          href={url}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-primary hover:underline"
          data-agent-open-link=""
        >
          <Icon name="ExternalLink" size={14} className="shrink-0" aria-hidden />
          {BLOCK_COPY.openInClaude}
        </a>
        {reach?.account ? (
          <p className="break-words text-muted-foreground" data-agent-open-account="">
            {BLOCK_COPY.signInAs(reach.account)}
          </p>
        ) : null}
        {!opensTheSession(url) && reach?.name ? (
          <p className="break-words text-muted-foreground">{BLOCK_COPY.pickSession(reach.name)}</p>
        ) : null}
      </div>

      {command ? (
        <div className="space-y-1">
          <p className="text-muted-foreground">{BLOCK_COPY.attach}</p>
          <div className="flex min-w-0 items-center gap-2">
            <code
              className="min-w-0 flex-1 break-words rounded border border-border bg-muted px-2 py-1 font-mono text-foreground"
              data-agent-open-command=""
            >
              {command}
            </code>
            <Button
              size="sm"
              variant="ghost"
              icon={copied ? "Check" : "Copy"}
              aria-label={copied ? BLOCK_COPY.copied : BLOCK_COPY.copy}
              title={copied ? BLOCK_COPY.copied : BLOCK_COPY.copy}
              onClick={() => void copy()}
            />
          </div>
        </div>
      ) : null}

      {onMessage ? (
        <Button size="sm" variant="secondary" icon="MessageSquare" onClick={onMessage}>
          {BLOCK_COPY.sendMessage}
        </Button>
      ) : null}
    </div>
  );
}

export function AgentOpenSession({
  phone,
  reach,
  externalLink,
  onMessage,
}: {
  phone: boolean;
  reach: AgentReach | null;
  externalLink?: string | null;
  onMessage?: () => void;
}) {
  return (
    <span data-agent-open="">
      <SheetButton label={BLOCK_COPY.openSession} icon="SquareTerminal" phone={phone} containFocus>
        {(close) => (
          <OpenSessionBody
            reach={reach}
            externalLink={externalLink}
            onMessage={
              onMessage
                ? () => {
                    close();
                    // After the sheet gave the focus back to this button.
                    window.setTimeout(onMessage, 50);
                  }
                : undefined
            }
          />
        )}
      </SheetButton>
    </span>
  );
}
