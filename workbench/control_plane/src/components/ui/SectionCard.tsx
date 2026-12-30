/**
 * SectionCard: the ONE section of a settings page (task 7095).
 *
 * A title, a line of help, and the controls. The class `page-card` puts it on
 * a card where the look has one calm ground (Aroh). Where the page itself is
 * the panel, the tokens of the class are empty, and the section stays plain.
 *
 * Do not add a border or a fill to a section by hand. The tokens are in
 * `globals.css`, "The edges of the page".
 *
 * Fence: `SectionCard.test.tsx`.
 */
import type { ReactNode } from "react";

export interface SectionCardProps {
  title: ReactNode;
  description?: ReactNode;
  /** An anchor, for a link into the page. The section can then take the focus
      when a link lands on it (`lib/revealOnHash.ts`, task 7135). */
  id?: string;
  /** The level of the title. A page with its own h2 above uses 3. */
  level?: 2 | 3;
  className?: string;
  children: ReactNode;
}

/** An outline and not a ring: it keeps the shadow of the card, and the gap shows
    the page behind it. The radius is the card's own, and never square. */
const ANCHOR_FOCUS =
  "focus-visible:rounded-[max(var(--page-card-radius),var(--radius-lg))] focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ring";

export function SectionCard({ title, description, id, level = 2, className = "", children }: SectionCardProps) {
  const Title = level === 3 ? "h3" : "h2";
  return (
    <section
      id={id}
      tabIndex={id ? -1 : undefined}
      data-section-card=""
      className={`page-card page-card-pad scroll-mt-4 ${id ? ANCHOR_FOCUS : ""} ${className}`}
    >
      <div className="mb-3">
        <Title className="flex items-center gap-2 text-sm font-semibold text-foreground">{title}</Title>
        {description ? <p className="mt-0.5 text-xs text-muted-foreground">{description}</p> : null}
      </div>
      {children}
    </section>
  );
}

export default SectionCard;
