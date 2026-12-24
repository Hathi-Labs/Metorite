"use client";

/**
 * SlidesView — a PowerPoint deck slide by slide (FV-2, task 5764).
 *
 * The server parses the deck (`lib/slidesPreview.ts` holds the answer). Each
 * slide is one card: "Slide 3 of 24", its title, its bullets with their level,
 * and its speaker notes in a closed, muted section. Text only: images, charts
 * and layout are out of scope. Design-system tokens only.
 */

import { slidesCutNote, type SlidesAnswer } from "@/lib/slidesPreview";

export default function SlidesView({ answer }: { answer: SlidesAnswer }) {
  const note = slidesCutNote(answer);
  if (answer.slides.length === 0) {
    return <p className="text-sm text-muted-foreground">This deck holds no slides.</p>;
  }
  return (
    <div className="flex flex-col gap-3">
      {note && <p className="text-xs text-muted-foreground">{note}</p>}
      <ol className="flex flex-col gap-3">
        {answer.slides.map((slide) => (
          <li key={slide.number} className="rounded border border-border bg-card p-4">
            <p className="text-xs text-muted-foreground tabular-nums">
              Slide {slide.number} of {answer.total}
            </p>
            {slide.title ? (
              <h3 className="mt-1 text-base font-semibold text-foreground">{slide.title}</h3>
            ) : (
              <p className="mt-1 text-sm italic text-muted-foreground">This slide has no text.</p>
            )}
            {slide.paragraphs.length > 0 && (
              <ul className="mt-2 flex flex-col gap-1 text-sm text-foreground">
                {slide.paragraphs.map((p, i) => (
                  <li
                    key={i}
                    style={{ paddingInlineStart: `${p.level * 1.25}rem` }}
                    className="flex gap-2"
                  >
                    <span aria-hidden className="text-muted-foreground">•</span>
                    <span className="min-w-0 break-words">{p.text}</span>
                  </li>
                ))}
              </ul>
            )}
            {slide.notes.length > 0 && (
              <details className="mt-3 text-sm text-muted-foreground">
                <summary className="cursor-pointer select-none text-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
                  Speaker notes
                </summary>
                <div className="mt-1 flex flex-col gap-1">
                  {slide.notes.map((n, i) => (
                    <p key={i} className="break-words">{n}</p>
                  ))}
                </div>
              </details>
            )}
          </li>
        ))}
      </ol>
    </div>
  );
}
