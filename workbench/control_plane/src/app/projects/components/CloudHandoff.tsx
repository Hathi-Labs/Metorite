"use client";

/**
 * The hand-off card of a Claude cloud place (CLD-3b, `metorite_forge.md`
 * §19.4). The Ask line and the "Ask an agent" dialog draw the same one.
 *
 * Who does what, and what they see next: a member presses Start on Claude
 * cloud. The prompt is on the clipboard and claude.ai opens in a new tab. The
 * member pastes and sends it there. This card keeps the prompt, with Copy and
 * Open Claude, for a tab that the browser blocked or a copy that failed.
 */

import { useState } from "react";

import Button from "@/components/ui/Button";
import { Textarea } from "@/components/ui/Input";

import { BLOCK_COPY } from "../lib/agentBlockCopy";
import { type Handoff, browserTools } from "../lib/cloudHandoff";
import { CLAUDE_CODE_URL } from "../lib/agentReach";

export function CloudHandoff({ handoff }: { handoff: Handoff }) {
  const [copied, setCopied] = useState(handoff.copied);
  /** True for the press on Copy that worked, so the button says so. */
  const [pressed, setPressed] = useState(false);

  async function copy() {
    try {
      await browserTools.copy(handoff.prompt);
      setCopied(true);
      setPressed(true);
    } catch {
      setCopied(false);
      setPressed(false);
    }
  }

  return (
    <div className="space-y-2 text-xs" data-cloud-handoff={copied ? "copied" : "not-copied"}>
      <p role="status" className={copied ? "text-muted-foreground" : "text-warning"}>
        {copied ? BLOCK_COPY.handoffCopied : BLOCK_COPY.handoffNotCopied}
      </p>
      <Textarea
        readOnly
        value={handoff.prompt}
        rows={6}
        inputSize="sm"
        aria-label={BLOCK_COPY.handoffPrompt}
        onFocus={(e) => e.currentTarget.select()}
        data-cloud-handoff-prompt=""
      />
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" variant="secondary" icon={pressed ? "Check" : "Copy"} onClick={() => void copy()}>
          {pressed ? BLOCK_COPY.copied : BLOCK_COPY.handoffCopy}
        </Button>
        <Button
          size="sm"
          icon="ExternalLink"
          data-cloud-handoff-open=""
          onClick={() => browserTools.open(CLAUDE_CODE_URL)}
        >
          {BLOCK_COPY.openClaude}
        </Button>
      </div>
      <p className="text-muted-foreground">{BLOCK_COPY.handoffShows}</p>
    </div>
  );
}
