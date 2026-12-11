"use client";

/**
 * The send state of a meeting that Metorite made, and what a member does next (MEET-2).
 *
 * The grid block and the event sheet draw it. While the invites go it says "Sending invites…".
 * After they went it offers Join and Copy link. A failure keeps the event, says why in one
 * line and offers Try again. The view carries no state of its own: the parent sends the calls.
 */
import Button from "@/components/ui/Button";

import { safeHttps, type ExternalView } from "../lib/externalEntries";
import { inviteStateLine } from "../lib/meetingSend";

/** What the block shows for a meeting, as plain facts a test can read. */
export interface MeetingFacts {
  line: string | null;
  joinUrl: string | null;
  canCopy: boolean;
  canRetry: boolean;
}

export function meetingFacts(view: ExternalView): MeetingFacts | null {
  const m = view.meeting;
  if (!m) return null;
  const url = !view.cancelled && (m.state === "sent" || m.state === "failed") ? safeHttps(view.conferenceUrl) : null;
  return {
    // A sent meeting with a link needs no line: Join says it. Without a link, the line says it went.
    line: m.state === "sent" && url ? null : inviteStateLine(m.state, m.error, !!m.stuck, view.cancelled),
    joinUrl: url,
    canCopy: !!url,
    // The server takes a Try again on a row pending for 2 minutes (meetings._CLAIM_SQL).
    canRetry: m.state === "failed" || (m.state === "pending" && !!m.stuck),
  };
}

export function MeetingActions({
  view,
  onCopy,
  onRetry,
  compact = false,
  showJoin = true,
}: {
  view: ExternalView;
  onCopy: (url: string) => void;
  onRetry: (id: string) => void;
  /** Inside a grid block: one small line, with no wrap. */
  compact?: boolean;
  /** The sheet draws its own Join, so it passes false. */
  showJoin?: boolean;
}) {
  const f = meetingFacts(view);
  if (!f) return null;
  const size = compact ? "text-[10px] leading-3" : "text-xs";
  const btn = compact ? "px-1 py-0 text-[10px] leading-3 underline" : "px-1.5 py-0.5 text-xs";
  return (
    <div className={`flex min-w-0 items-center gap-1.5 ${compact ? "flex-nowrap overflow-hidden" : "flex-wrap"}`}>
      {f.line && (
        <span role="status" className={`${size} min-w-0 ${compact ? "truncate" : ""} ${view.meeting?.state === "failed" ? "text-destructive" : "text-muted-foreground"}`}>
          {f.line}
        </span>
      )}
      {showJoin && f.joinUrl && (
        <Button
          variant="text"
          size="none"
          radius="keep"
          layout=""
          href={f.joinUrl}
          target="_blank"
          rel="noopener noreferrer"
          onClick={(e: React.MouseEvent) => e.stopPropagation()}
          className={btn}
        >
          Join
        </Button>
      )}
      {f.canCopy && f.joinUrl && (
        <Button
          variant="text"
          size="none"
          radius="keep"
          layout=""
          type="button"
          onClick={(e: React.MouseEvent) => {
            e.stopPropagation();
            onCopy(f.joinUrl as string);
          }}
          className={btn}
        >
          Copy link
        </Button>
      )}
      {f.canRetry && (
        <Button
          variant="text"
          size="none"
          radius="keep"
          layout=""
          type="button"
          onClick={(e: React.MouseEvent) => {
            e.stopPropagation();
            onRetry(view.id);
          }}
          className={btn}
        >
          Try again
        </Button>
      )}
    </div>
  );
}
