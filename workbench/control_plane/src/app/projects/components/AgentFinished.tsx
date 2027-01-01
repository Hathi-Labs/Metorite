"use client";

/**
 * The Finished state of the agent block (FORGE-W5, `metorite_forge.md` §11.6).
 *
 * Who does what, and what they see next: the agent ended, and the member sees
 * its summary, one tile for each result, and two buttons. "Looks good, close
 * the task" moves the task to done. "Ask for a change" opens a box with the
 * cursor in it, and Send writes the reply that reopens the session. Earlier
 * sessions are one folded line.
 *
 * READY-4 (§21.12): with `change`, the host shows the Ask line under this card,
 * and Send there starts a new session. This card then has no box of its own.
 */

import { useState } from "react";

import Icon from "@/components/Icon";
import Button from "@/components/ui/Button";
import { MarkdownBody } from "@/components/MarkdownMessage";

import type { ResultTile } from "../lib/agentBlock";
import { BLOCK_COPY } from "../lib/agentBlockCopy";
import { AgentBlockFrame } from "./AgentBlockFrame";
import { AgentBlockHead } from "./AgentBlockHead";
import { AgentReplyBox } from "./AgentReplyBox";
import { AgentResultTiles } from "./AgentResultTiles";

interface Props {
  who: string;
  /** True when the session ended with an error. */
  failed: boolean;
  /** "14:32, took 18 min". */
  when: string | null;
  summary: string | null;
  tiles: readonly ResultTile[];
  /** The count of sessions before this one. */
  earlier: number;
  busy: boolean;
  /** `null` when no done status exists, or the task is done already. */
  onCloseTask: (() => void) | null;
  onSendChange: (text: string) => Promise<boolean>;
  /** The Ask line of the host is the box (READY-4). Null: the box of this card. */
  change?: { open: boolean; onToggle: (open: boolean) => void } | null;
  /** A failed session starts again from the Ask state. */
  onAskAgain: () => void;
  /** The Details fold, or null. */
  details: React.ReactNode;
  error: string | null;
  /** The status of the session, kept on `data-agent-run-panel`. */
  status?: string;
}

export function AgentFinished({
  who,
  failed,
  when,
  summary,
  tiles,
  earlier,
  busy,
  onCloseTask,
  onSendChange,
  change = null,
  onAskAgain,
  details,
  error,
  status,
}: Props) {
  const [changing, setChanging] = useState(false);
  const [text, setText] = useState("");

  async function send() {
    if (!text.trim()) return;
    if (await onSendChange(text.trim())) {
      setText("");
      setChanging(false);
    }
  }

  return (
    <AgentBlockFrame
      state={failed ? "failed" : "finished"}
      status={status}
      tone={failed ? "warn" : "ok"}
      label={BLOCK_COPY.askLabel}
      foot={
        change?.open ? (
          <Button variant="ghost" size="sm" data-agent-change-back="" onClick={() => {
              setChanging(false);
              change.onToggle(false);
            }}>
            {BLOCK_COPY.goBack}
          </Button>
        ) : changing && !change ? (
          <AgentReplyBox
            value={text}
            onChange={setText}
            onSend={() => void send()}
            busy={busy}
            label={BLOCK_COPY.changeBoxLabel}
            placeholder={BLOCK_COPY.changePlaceholder}
            sendLabel={BLOCK_COPY.sendChange}
            autoFocus
            rows={2}
          />
        ) : failed ? (
          <Button size="sm" icon="RotateCw" disabled={busy} data-agent-ask-again="" onClick={onAskAgain}>
            {BLOCK_COPY.askAgain}
          </Button>
        ) : (
          <>
            {onCloseTask ? (
              <Button size="sm" icon="Check" disabled={busy} data-agent-close-task="" onClick={onCloseTask}>
                {BLOCK_COPY.closeTask}
              </Button>
            ) : null}
            <Button
              variant="secondary"
              size="sm"
              icon="MessageSquarePlus"
              disabled={busy}
              data-agent-ask-change=""
              onClick={() => {
                // The list can still load. When it says "as before", the box of this card opens.
                setChanging(true);
                change?.onToggle(true);
              }}
            >
              {BLOCK_COPY.askChange}
            </Button>
          </>
        )
      }
    >
      <AgentBlockHead
        icon={failed ? "CircleAlert" : "CircleCheck"}
        iconClass={failed ? "text-warning" : "text-success"}
        title={failed ? BLOCK_COPY.stoppedWithError(who) : BLOCK_COPY.finished(who)}
        time={when}
      />
      {summary ? (
        <div className="max-w-prose text-sm text-foreground" data-agent-summary="">
          <MarkdownBody content={summary} />
        </div>
      ) : (
        <p className="text-sm text-muted-foreground">{BLOCK_COPY.nothingToSum}</p>
      )}
      <AgentResultTiles tiles={tiles} />
      {error ? (
        <p role="alert" className="text-xs text-destructive">
          {error}
        </p>
      ) : null}
      {earlier > 0 ? (
        <p className="flex items-center gap-1.5 text-xs text-muted-foreground" data-agent-earlier="">
          <Icon name="History" size={12} className="shrink-0" aria-hidden />
          {BLOCK_COPY.earlier(earlier)}
        </p>
      ) : null}
      {details}
    </AgentBlockFrame>
  );
}
