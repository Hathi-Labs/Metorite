"use client";

/**
 * One line to tell the agent something (FORGE-W5): a box and Send. The Works
 * state keeps it in the foot of the block, and Finished uses it for "Ask for a
 * change". The host owns the write (`replyPayload` through `agentRunsApi.post`).
 */

import { useEffect, useRef } from "react";

import Button from "@/components/ui/Button";
import { Textarea } from "@/components/ui/Input";

export function AgentReplyBox({
  value,
  onChange,
  onSend,
  busy,
  label,
  placeholder,
  sendLabel,
  autoFocus = false,
  rows = 1,
  inputRef,
  maxLength,
}: {
  value: string;
  onChange: (next: string) => void;
  onSend: () => void;
  busy: boolean;
  label: string;
  placeholder: string;
  sendLabel: string;
  /** Put the cursor in the box when it mounts. */
  autoFocus?: boolean;
  rows?: number;
  /** The host moves the cursor here (FORGE-STEER). */
  inputRef?: React.MutableRefObject<HTMLTextAreaElement | null>;
  /** The most that the server takes. The box stops there. */
  maxLength?: number;
}) {
  const box = useRef<HTMLTextAreaElement | null>(null);
  useEffect(() => {
    if (autoFocus) box.current?.focus();
  }, [autoFocus]);
  return (
    <div className="flex min-w-0 flex-1 items-end gap-2" data-agent-reply="">
      <Textarea
        ref={(el) => {
          box.current = el;
          if (inputRef) inputRef.current = el;
        }}
        className="min-w-0 flex-1 resize-none"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          // Enter sends, Shift+Enter makes a new line. A key of an input
          // method that is still composing is not a send.
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing && value.trim() && !busy) {
            e.preventDefault();
            onSend();
          }
        }}
        aria-label={label}
        placeholder={placeholder}
        rows={rows}
        maxLength={maxLength}
        inputSize="sm"
        disabled={busy}
      />
      <Button
        className="shrink-0"
        size="sm"
        variant="secondary"
        icon="Send"
        disabled={busy || !value.trim()}
        aria-label={sendLabel}
        title={sendLabel}
        onClick={onSend}
      >
        <span className="hidden @md:inline">{sendLabel}</span>
      </Button>
    </div>
  );
}
