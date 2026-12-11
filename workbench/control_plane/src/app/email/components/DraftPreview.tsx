/**
 * PW-1 (Metorite task 5787, `proactive_agent.md` §13.6). The start of a
 * follow-up draft, READ ONLY. My Day's `no_answer` card shows it under the
 * row, so the member sees what Mira wrote before they open it.
 *
 * It holds no control. "Review and send" on the card opens the draft in the
 * email app, and the email app's own Send sends it. So nothing goes out
 * from here. The gateway gives the text with no quoted chain, on one line,
 * and short (`digest.DRAFT_PREVIEW_CHARS`). This draws at most three lines.
 *
 * Tokens only, as the why box of a feed card (`DESIGN_SYSTEM.md`).
 */
export default function DraftPreview({ text, className = "" }: { text: string; className?: string }) {
  return (
    <figure
      data-draft-preview=""
      className={`m-0 min-w-0 rounded-lg border border-border bg-secondary/50 px-3 py-2 ${className}`}
    >
      <figcaption className="text-xs font-medium text-muted-foreground">Draft, not sent</figcaption>
      <blockquote className="m-0 mt-1 line-clamp-3 break-words text-sm text-foreground">{text}</blockquote>
    </figure>
  );
}
